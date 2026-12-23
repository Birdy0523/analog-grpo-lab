import os
import random
import shutil
from pathlib import Path
import numpy as np
import torch
import main_AMP_grpo as driver
import AmpEnv

seed = int(os.environ['AG_SEED'])
random.seed(seed)
np.random.seed(seed)
torch.manual_seed(seed)
torch.set_num_threads(1)
AmpEnv.multiprocessing.cpu_count = lambda: int(os.environ['AG_WORKERS'])
original_payload = driver.GRPOAgent._build_best_record_payload
original_train = driver.GRPOAgent.train
original_rollout = driver.GRPOAgent.rollout


def save_recovery(agent, step):
    # Keep one local snapshot per attempt, separate from the published results.
    path = Path(os.environ['AG_COUNT']).with_name('recovery.pt')
    temp = path.with_suffix('.tmp')
    state = {
        'circuit': os.environ['AG_CIRCUIT'],
        'seed': seed,
        'step': step,
        'agent': agent,
        'env': agent.env,  # GRPOAgent.__getstate__ excludes the environment.
        'python_rng': random.getstate(),
        'numpy_rng': np.random.get_state(),
        'torch_rng': torch.get_rng_state(),
    }
    try:
        with temp.open('wb') as output:
            torch.save(state, output)
            output.flush()
            os.fsync(output.fileno())
        temp.replace(path)
        print(f'[OK] Recovery snapshot after step {step}: {path}')
    except Exception as error:
        print(f'[WARN] Could not save recovery snapshot at step {step}: {error}')


def rollout(self, num_circuits=1, verbose=True, step=1):
    # Capture the previous step after all updates and before the next sample.
    completed = step - 1
    if completed == 1 or (completed > 0 and completed % 10 == 0):
        save_recovery(self, completed)
    return original_rollout(self, num_circuits=num_circuits, verbose=verbose, step=step)


def payload(self, ep, *args, **kwargs):
    record = original_payload(self, ep, *args, **kwargs)
    record['action_normalized'] = self._json_safe(ep.action)
    record['action_real'] = self._json_safe(driver._real_action_from_episode(self.env, ep))
    return record


def train(self, *args, **kwargs):
    work = Path(os.environ['AG_COUNT']).parent
    if os.environ.get('LAB_RESUME') == '1':
        # Only load our own trusted local state. Never accept checkpoints from downloads.
        saved = torch.load(work / 'recovery.pt', map_location='cpu', weights_only=False)
        n = saved['step']
        if (saved['seed'] != seed or saved['circuit'] != os.environ['AG_CIRCUIT']
                or not 0 < n < kwargs['num_steps'] or not saved['agent'].optimizer.state):
            raise ValueError('Checkpoint mismatch or missing optimizer state')
        self.__dict__.update(saved['agent'].__dict__)
        self.env = saved['env']
        self._lab_completed = n
        random.setstate(saved['python_rng'])
        np.random.set_state(saved['numpy_rng'])
        torch.set_rng_state(saved['torch_rng'])
        print(f'[OK] Restored {n} completed steps')
    (work / 'archive.txt').write_text(str(self._training_saves_dir))
    os.environ['AG_PHASE'] = 'train'
    result = original_train(self, *args, **kwargs)
    os.environ['AG_PHASE'] = 'final'
    for archive in Path(self._training_saves_dir).rglob('*archive_latest.json'):
        shutil.copy2(archive, archive.with_name('pre_final_' + archive.name))
    return result


if __name__ == '__main__':
    driver.GRPOAgent._build_best_record_payload = payload
    driver.GRPOAgent.rollout = rollout
    driver.GRPOAgent.train = train
    driver.main()
