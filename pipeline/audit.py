"""Independent real-corner checks on the author's exported amplifier designs.

The default checks the first replayable verified-PVT recommendation.  Increase
--limit, or use --limit 0 for all replayable designs in that family.  Historical
Pareto, final-test Pareto and capped recommendation sets remain separately named.
If no verified-PVT action is available the fallback to TT is explicit. Each
finished corner, including a failed measurement, is checkpointed atomically.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import chdir
from itertools import product
from pathlib import Path

import numpy as np


CONDITIONS = [('tt', None, None), *product(
    ('ss', 'fs', 'tt', 'sf', 'ff'), ('1v62', '1v98'), ('-25C', '125C'))]
SOURCES = {
    'pvt_recommended': 'recommended_candidates_verified_pvt/recommended_candidates.json',
    'pvt_history': 'logs/verified_pvt_pareto_archive_latest.json',
    'pvt_final': 'top_designs_verified_pvt/top_designs_summary.json',
    'tt_recommended': 'recommended_candidates_tt/recommended_candidates.json',
    'tt_history': 'logs/best_pareto_archive_latest.json',
    'tt_final': 'top_designs_tt/top_designs_summary.json',
}
MEASURES = ('dcgain_', 'gain_bandwidth_product_', 'phase_margin', 'dcpsrp',
            'dcpsrn', 'cmrrdc', 'sr_rise', 'sr_fall', 'ivdd25', 'vout25')
METRICS = {'gain_db': 'dcgain', 'gbw_hz': 'GBW', 'pm_deg': 'phase_margin (deg)',
           'sr_v_per_us': 'sr', 'power_mw_author': 'Power', 'FOML': 'FOML',
           'FOMS': 'FOMS', 'active_area_author': 'Active Area', 'psrp_db': 'PSRP',
           'psrn_db': 'PSRN', 'cmrr_db': 'cmrrdc', 'setting_time_s': 'setting_time',
           'constraint_reward': 'constraint_reward', 'env_reward': 'reward'}
SCORES = ('phase_margin_score', 'dcgain_score', 'PSRP_score', 'PSRN_score',
          'cmrrdc_score', 'settlingTime_score')
ERROR = re.compile(r"^\s*(?:fatal error|error:|.*couldn.t be loaded|.*simulation interrupted"
                   r"|.*timestep too small|.*simulation\(s\) aborted)", re.I | re.M)


def clean(value):
    if isinstance(value, (np.generic, np.ndarray)):
        return clean(value.tolist())
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return None if isinstance(value, float) and not math.isfinite(value) else value


def encode(data):
    return (json.dumps(clean(data), ensure_ascii=False, allow_nan=False,
                       sort_keys=True, indent=2) + '\n').encode('utf-8')


def save_json(path, data):
    tmp = path.with_suffix('.json.tmp')
    tmp.write_bytes(encode(data))
    tmp.replace(path)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def label(condition):
    return '_'.join(condition) if condition[1] else 'tt_nominal'


def collect(archive, env, normalizer):
    """Deduplicate identical physical designs, keeping each original list index."""
    groups = {'pvt': {}, 'tt': {}}
    stats = {}
    for source, relative in SOURCES.items():
        path = archive / relative
        if source.endswith('_history'):
            pre_final = path.with_name('pre_final_' + path.name)
            if pre_final.is_file():
                path = pre_final
                relative = path.relative_to(archive).as_posix()
        rows = json.loads(path.read_bytes()) if path.is_file() else []
        if not isinstance(rows, list):
            raise ValueError(f'Expected list of candidates at {path}')
        missing = []
        stats[source] = {'file': relative, 'found': path.is_file(), 'count': len(rows),
                         'unreplayable': missing, 'sha256': sha(path) if path.is_file() else None}
        for rank, row in enumerate(rows, 1):
            try:
                action = row.get('action_normalized')
                real = row.get('action_real')
                if action is not None:
                    action = np.asarray(action, dtype=np.float32)
                    if action.shape != (env.action_dim,) or not np.isfinite(action).all():
                        raise ValueError('invalid normalized action')
                    generated = normalizer.action(action)
                    if real is not None and not np.allclose(generated, real, rtol=1e-6, atol=1e-13):
                        raise ValueError('physical and normalized actions disagree')
                    if real is None:
                        real = generated
                if real is None:
                    raise ValueError('historical record does not contain sizing parameters')
                real = np.asarray(real, dtype=float)
                if real.shape != (env.action_dim,) or not np.isfinite(real).all():
                    raise ValueError('invalid size vector')
                if (real < env.action_space_low).any() or (real > env.action_space_high).any():
                    raise ValueError('size vector outside configured bounds')
                params = clean(env._parse_action_to_params(real))
            except (TypeError, ValueError, IndexError) as error:
                missing.append({'rank': rank, 'reason': str(error)})
                continue
            key = hashlib.sha256(encode(params)).hexdigest()[:20]
            family = groups[source.split('_')[0]]
            d = family.setdefault(key, {'id': key, 'params': params, 'action_normalized': clean(action),
                                        'sources': []})
            d['sources'].append({'set': source, 'rank': rank, 'origin': row.get('candidate_source'),
                                 'training_reward': row.get('training_reward'),
                                 'found_at_step': row.get('found_at_step'),
                                 'design_idx': row.get('design_idx')})
    chosen = 'pvt' if groups['pvt'] else 'tt'
    return chosen, list(groups[chosen].values()), stats


def inspect_corner(folder, condition, env, info, error):
    """Distinguish a missing measurement from a measured constraint violation."""
    issues = [error] if error else []
    proc, voltage, temp = condition
    for key in ('ACDC_cir_path', 'Tran_cir_path'):
        deck = folder / Path(env.path[key]).name
        text = deck.read_text(errors='replace')
        supply = voltage.replace('v', '.') if voltage else '1.8'
        if (f'/corners/{proc}.spice' not in text or f'/corners/{proc}/specialized_cells.spice' not in text
                or f'.PARAM supply_voltage = {supply}' not in text
                or (temp and f'.temp {temp[:-1]}' not in text)):
            issues.append(f'wrong PVT inputs in {deck.name}')
    for key in ('ac_results_path', 'dc_results_path', 'GBW_PM_path', 'tran_results_path',
                'op_results_path', 'tran_dat_path'):
        path = folder / Path(env.path[key]).name
        if not path.is_file() or not path.stat().st_size:
            issues.append(f'missing {path.name}')
    values = {}
    for filename in ('ACDC.log', 'Tran.log'):
        path = folder / filename
        if not path.is_file():
            issues.append(f'missing {filename}')
            continue
        text = path.read_text(errors='replace')
        if ERROR.search(text):
            issues.append(f'simulation diagnostics in {filename}')
        for key, raw in re.findall(r'^\s*(\w+)\s*=\s*(\S+)', text, re.M):
            if key.lower() in MEASURES:
                try:
                    number = float(raw)
                    if math.isfinite(number):
                        values[key.lower()] = number
                except ValueError:
                    pass
    for key in MEASURES:
        if key not in values:
            issues.append(f'unavailable {key}')
    for key in (*METRICS.values(), *SCORES):
        if info.get(key) is None:
            issues.append(f'invalid {key}')
    if (info.get('GBW') or 0) <= 0 or abs(info.get('phase_margin (deg)') or 0) < 1e-6:
        issues.append('zero/absent crossing or near-zero phase')
    if not 0 < (info.get('dcgain') or 0) < 250:
        issues.append('suspect gain')
    if (info.get('Power') or 0) <= 0 or any(values.get(k, 0) <= 0 for k in ('sr_rise', 'sr_fall')):
        issues.append('nonpositive or missing power/slew rate')
    return issues, values


def simulate(env, action_dir, files, params, condition, circuit, design_id):
    name = label(condition)
    folder = action_dir / ('tt' if name == 'tt_nominal' else name)
    folder.mkdir()
    env._prepare_pvt_files(str(action_dir), str(folder), files, *condition)
    info, error = {}, None
    try:
        observation, info, _ = env.do_simulation(str(folder), params)
        info = clean(info or {})
        if observation is None or not np.isfinite(observation).all():
            error = 'invalid operating-point observation'
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    issues, values = inspect_corner(folder, condition, env, info, error)
    row = {'circuit': circuit, 'design_id': design_id, 'corner': name,
           'status': 'inspect_raw' if issues else 'readable', 'issues': ' | '.join(issues)}
    # Raw information, including any upstream fallback values, stays in the zip.
    row.update({k: info.get(v) if not issues else None for k, v in METRICS.items()})
    row['pm_45_90'] = None if issues else 45 <= row['pm_deg'] <= 90
    row['six_violations'] = None if issues else sum(info[k] < 0 for k in SCORES)
    row['env_targets_met'] = None if issues else info['reward'] >= 0
    return folder, {'row': row, 'measurements': values, 'info': info}


def commit_corner(path, folder, evidence, design, action_dir, env, signature):
    """Keep the last good ZIP intact if the machine stops during a write."""
    tmp = path.with_suffix('.zip.tmp')
    if path.exists():
        shutil.copyfile(path, tmp)
    with zipfile.ZipFile(tmp, 'a' if path.exists() else 'w',
                         compression=zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        if not path.exists():
            z.writestr('design.json', encode({'signature': signature, **design}))
            variables = action_dir / Path(env.path['vars_path']).name
            z.write(variables, variables.name)
            for key in ('netlist_path', 'dev_params_path', 'op_mean_std_path'):
                source = Path(env.path[key])
                z.write(source, source.name)
            source = Path(env.circuit_config['config_path'])
            z.write(source, source.name)
        name = evidence['row']['corner']
        for f in sorted(folder.iterdir()):
            if f.is_file() and not f.is_symlink():
                z.write(f, f'{name}/{f.name}')
        z.writestr(f'{name}/evidence.json', encode(evidence))
    tmp.replace(path)


def verify(env, design, out, signature, workers, circuit):
    path = out / f"design_{design['id']}.zip"
    checked = {}
    if path.is_file():
        with zipfile.ZipFile(path) as z:
            metadata = json.loads(z.read('design.json'))
            if signature != metadata['signature'] or metadata['params'] != design['params']:
                raise RuntimeError(f'Conflicting provenance in {path}, use a separate --out')
            for f in z.namelist():
                if f.endswith('/evidence.json'):
                    row = json.loads(z.read(f))['row']
                    checked[row['corner']] = row
    missing = [c for c in CONDITIONS if label(c) not in checked]
    if missing:
        action_dir = Path(env.base_sim_dir) / design['id']
        action_dir.mkdir()
        files = [Path(env.path[k]).name for k in ('ACDC_cir_path', 'Tran_cir_path')]
        env._prepare_action_files(str(action_dir), files)
        env._write_vars_file(str(action_dir), design['params'])
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(simulate, env, action_dir, files, design['params'], condition,
                                   circuit, design['id']) for condition in missing]
            for future in as_completed(futures):
                folder, evidence = future.result()
                commit_corner(path, folder, evidence, design, action_dir, env, signature)
                row = evidence['row']
                checked[row['corner']] = row
                print(circuit, design['id'], row['corner'], row['status'], row['issues'], flush=True)
        shutil.rmtree(action_dir)
    return [checked[label(condition)] for condition in CONDITIONS]


def summarize(design, rows):
    valid = [row for row in rows if row['status'] == 'readable']
    worst = min(valid, key=lambda row: row['env_reward']) if len(valid) == len(CONDITIONS) else None
    return {'design_id': design['id'], 'sources': design['sources'],
            'readable_corners': len(valid), 'total_corners': len(rows),
            'pm_45_90_corners': sum(row['pm_45_90'] for row in valid),
            'env_targets_met_corners': sum(row['env_targets_met'] for row in valid),
            'six_constraint_violations_readable': sum(row['six_violations'] for row in valid),
            'nominal': rows[0], 'min_env_reward_corner': worst['corner'] if worst else None,
            'min_env_reward': worst['env_reward'] if worst else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('project', 'archive', 'out'):
        parser.add_argument('--' + key, required=True, type=lambda p: Path(p).resolve())
    parser.add_argument('--circuit', required=True)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--limit', type=int, default=1, help='Maximum unique designs, 0 for all')
    args = parser.parse_args()
    if args.workers < 1 or args.limit < 0 or not re.fullmatch('amp_[a-z0-9_]+', args.circuit):
        parser.error('Invalid worker count, limit, or circuit')
    if not args.archive.is_dir() or not (args.project / 'AmpEnv.py').is_file():
        parser.error('Check --archive and --project')
    sys.path.insert(0, str(args.project))
    os.chdir(args.project)
    from circuit_config_loader import CircuitConfigLoader
    from AmpEnv import AmpEnv
    from utils import ActionNormalizer

    cfg = CircuitConfigLoader().get_circuit_config(args.circuit)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    os.environ['AG_CIRCUIT'] = args.circuit
    os.environ['AG_PHASE'] = 'pvt_audit'
    inputs = [Path(cfg['config_path']), Path('AmpEnv.py'), Path('utils.py'),
              *(Path(cfg['paths'][key]) for key in ('ACDC_cir_path', 'Tran_cir_path',
                'dev_params_path', 'netlist_path', 'op_mean_std_path'))]
    hashes = {f.name: sha(f) for f in inputs}
    # AmpEnv.__init__ clears cwd/simulation_output. Give it a private scratch
    # directory, then restore project cwd for the author's Sky130 include paths.
    with tempfile.TemporaryDirectory(prefix='audit-', dir=args.project) as scratch:
        with chdir(scratch):
            env = AmpEnv(cfg)
        normalizer = ActionNormalizer(env.action_space_low, env.action_space_high, env.action_space_step)
        family, designs, sources = collect(args.archive, env, normalizer)
        signature = hashlib.sha256(encode([args.circuit, hashes, sources])).hexdigest()
        selected = designs[:args.limit or None]
        summary = {'circuit': args.circuit, 'family': family if selected else None,
                   'archive': str(args.archive), 'sources': sources, 'input_sha256': hashes,
                   'unique_replayable_in_family': len(designs), 'designs_selected': len(selected),
                   'limit': args.limit, 'checked_constraints': SCORES,
                   'scope': 'Independent audit. Six component scores from AmpEnv.constraint_reward. '
                            'The minimum environment reward differs from the GRPO selection criterion. '
                            'The supplied benches derive power from Ivdd25 at a fixed 1.8 V.',
                   'status': 'running' if selected else 'no_replayable_candidate', 'designs': []}
        save_json(out / 'summary.json', summary)
        if not selected:
            print('No replayable candidate. See summary.json for missing actions.', flush=True)
            return 2
        rows = []
        for design in selected:
            corner_rows = verify(env, design, out, signature, min(args.workers, 21), args.circuit)
            rows.extend(corner_rows)
            summary['designs'].append(summarize(design, corner_rows))
            tmp = out / 'pvt_metrics.csv.tmp'
            with tmp.open('w', newline='', encoding='utf-8') as file:
                writer = csv.DictWriter(file, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
            tmp.replace(out / 'pvt_metrics.csv')
            save_json(out / 'summary.json', summary)
        summary['total_corners'] = len(rows)
        summary['readable_corners'] = sum(row['status'] == 'readable' for row in rows)
        summary['status'] = ('readable' if summary['readable_corners'] == len(rows) else 'inspect_raw')
        save_json(out / 'summary.json', summary)
        print(f"{args.circuit} {family}: {len(selected)}/{len(designs)} unique designs audited, "
              f"{summary['readable_corners']}/{len(rows)} readable corners", flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
