"""Recover test evaluation after a supervisor interruption; never train or tune."""
import argparse
import hashlib
import json
import time
from pathlib import Path
import psutil
from recomendai.ml.experiment import supervised
from recomendai.ml.data import dump


def resume(root,adopt_pid=None):
    root=Path(root).resolve();reports=root/'reports'
    if (reports/'complete.json').exists():return json.loads((reports/'complete.json').read_text())
    selection_path=reports/'selection.json'
    selection_bytes=selection_path.read_bytes();selection=json.loads(selection_bytes)
    signature=hashlib.sha256(selection_bytes).hexdigest()
    names={'popularity':'popularity','item_item':'item','factorization':'factorization'}
    kinds=[names[r['model']] for r in selection['finalists']]
    if set(kinds)!={'popularity','item','factorization'}:raise ValueError('Incomplete frozen selection')
    models={k:hashlib.sha256((root/'final'/k/'model.pkl').read_bytes()).hexdigest() for k in kinds}
    data=json.loads((root/'data_reference.json').read_text())['path']
    started=(root/'data_summary.json').stat().st_mtime
    recovery={'selection_sha256':signature,'model_sha256':models,'adopted_worker':None,'skipped_tests':[],'new_tests':[]}
    if adopt_pid:
        proc=psutil.Process(adopt_pid);cmd=proc.cmdline()
        if 'recomendai.ml.experiment' not in cmd or '--action' not in cmd or cmd[cmd.index('--action')+1]!='test':raise ValueError('PID is not a test worker')
        raw=Path(cmd[cmd.index('--report')+1]);target=raw if raw.is_absolute() else Path(proc.cwd())/raw
        if target.resolve().parent!=reports or target.name not in {f'test_{k}.json' for k in kinds}:raise ValueError('Worker report is outside the frozen experiment')
        initial_elapsed=time.time()-proc.create_time();adopted=time.monotonic();peak=0
        while proc.is_running() and proc.status()!=psutil.STATUS_ZOMBIE:
            rss=proc.memory_info().rss;peak=max(peak,rss)
            elapsed=initial_elapsed+time.monotonic()-adopted
            if rss>20*1024**3 or elapsed>14400:
                proc.terminate();raise RuntimeError('Recovered worker exceeded original resource budget')
            print(f'Waiting for existing {target.name}: elapsed={elapsed:.0f}s, RSS={rss/1024**2:.0f}MiB',flush=True)
            time.sleep(30)
        if not target.exists():raise RuntimeError('Existing worker ended without a complete report; do not retry automatically')
        value=json.loads(target.read_text())
        if value.get('failed'):raise RuntimeError('Existing worker reported a failure')
        value.update(recovered_after_supervisor_interruption=True,adoption_peak_rss_bytes=peak,
                     adoption_seconds=time.monotonic()-adopted,supervisor_peak_rss_bytes=None)
        dump(target,value)
        recovery['adopted_worker']={'pid':adopt_pid,'report':target.name,'monitored_seconds':time.monotonic()-adopted}
    for kind in kinds:
        report=reports/f'test_{kind}.json'
        if report.exists():
            value=json.loads(report.read_text())
            if value.get('failed') or not report.with_suffix('.users.json').exists():raise RuntimeError('Existing test incomplete; manual audit required')
            recovery['skipped_tests'].append(kind)
            continue
        # An active orphan must be adopted rather than evaluated twice.
        for proc in psutil.process_iter(['cmdline','cwd']):
            try:
                cmd=proc.info['cmdline'] or []
                if 'recomendai.ml.experiment' not in cmd or '--report' not in cmd:continue
                raw=Path(cmd[cmd.index('--report')+1]);target=raw if raw.is_absolute() else Path(proc.info['cwd'])/raw
                if target.resolve()==report:raise RuntimeError('Test worker still active; adopt its PID')
            except (psutil.Error,TypeError):pass
        remaining=43200-(time.time()-started)
        if remaining<=0:raise TimeoutError('Original total experiment budget exceeded')
        print(f'Running only missing frozen test: {kind}',flush=True)
        value=supervised(['--data',data,'--action','test','--folder',str(root/'final'/kind)],report,min(14400,remaining))
        if value.get('failed'):raise RuntimeError('Test incomplete; selection remains frozen')
        recovery['new_tests'].append(kind)
    if selection_path.read_bytes()!=selection_bytes:raise RuntimeError('Frozen selection changed during recovery')
    for kind,expected in models.items():
        if hashlib.sha256((root/'final'/kind/'model.pkl').read_bytes()).hexdigest()!=expected:raise RuntimeError('Frozen model changed during recovery')
    dump(reports/'recovery.json',recovery)
    result={'winner':selection['winner'],'seconds':time.time()-started,'recovered_after_server_restart':True,
            'wall_time_origin':'data_summary.json timestamp; approximate original start; includes interruption',
            'selection_sha256':signature}
    dump(reports/'complete.json',result)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--adopt-pid',type=int)
    a=p.parse_args();print(json.dumps(resume(a.root,a.adopt_pid),indent=2))
