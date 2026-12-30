"""Run the Blood app as a separate package against a disposable private relay."""
import json
import os
import subprocess
import tempfile
from pathlib import Path
from interop import LOCAL, ROOT, listening, run

with tempfile.TemporaryDirectory() as tmp:
    with listening(LOCAL, Path(tmp)) as (_, address):
        relay = json.loads(run([LOCAL, 'parse', address]))['Region'][0]
        relay.update(RegionID=1, RegionCode='test')
        relay['Nodes'][0].update(RegionID=1, Name='local')
        lib = str(ROOT/'sdk/fibrin/lib')
        env = dict(os.environ, DYLD_LIBRARY_PATH=lib, LD_LIBRARY_PATH=lib)
        subprocess.run([ROOT/'build/roundtrip', json.dumps({'region': relay})],
                       env=env, check=True, timeout=35)
