"""Phase 9: spoken navigation (frontend/src/lib/voiceCommands.ts) in English, Kannada and Hindi."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node not installed")

CASES = [
    (["scan"], "/scan"), (["Open the camera please"], "/scan"), (["show my plants"], "/plants"),
    (["what's the weather"], "/weather"), (["is it going to rain"], "/weather"), (["disease risk"], "/alerts"),
    (["diseases"], "/library"), (["scan history"], "/scan"),   # "scan" is checked before "history"
    (["history"], "/history"), (["go home"], "/home"),
    (["ಸ್ಕ್ಯಾನ್ ಮಾಡಿ"], "/scan"), (["ಹವಾಮಾನ ಹೇಗಿದೆ"], "/weather"), (["ರೋಗದ ಅಪಾಯ"], "/alerts"), (["ರೋಗಗಳು"], "/library"),
    (["ನನ್ನ ಗಿಡ"], "/plants"),
    (["स्कैन करो"], "/scan"), (["मौसम बताओ"], "/weather"), (["रोग का खतरा"], "/alerts"), (["मेरे पौधे"], "/plants"),
    (["इतिहास"], "/history"),
    (["banana", "planet"], None),          # 'planet' must not match 'plant' (whole words for English)
    (["blah", "my plants"], "/plants"),    # any recogniser alternative may match
    ([], None),
]


def test_voice_commands(tmp_path):
    (tmp_path / "run.mts").write_text(
        f'import {{ matchCommand }} from "{(ROOT / "frontend/src/lib/voiceCommands.ts").as_posix()}";\n'
        'const cases = JSON.parse(process.argv[2]);\n'
        'process.stdout.write(JSON.stringify(cases.map((c) => matchCommand(c))));\n')
    p = subprocess.run([NODE, "--experimental-strip-types", "--no-warnings", str(tmp_path / "run.mts"),
                        json.dumps([c for c, _ in CASES])], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    got = json.loads(p.stdout)
    bad = [(c, want, g) for (c, want), g in zip(CASES, got) if g != want]
    assert not bad, bad
