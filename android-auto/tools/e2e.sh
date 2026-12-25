#!/usr/bin/env bash
# Runs the app's live tests (LiveBoardTest) against a throwaway board (tools/e2e_board.py): fake HOME,
# one fake session, nothing real touched. Uses the server's speech service (127.0.0.1:8791) for one real
# speak -> dictate round trip when it is running; otherwise that test is skipped.
set -euo pipefail
: "${ANDROID_HOME:=$HOME/Android/Sdk}"; export ANDROID_HOME   # a worktree has no local.properties
here="$(cd "$(dirname "$0")/.." && pwd)"
scratch="$(mktemp -d -t car-e2e-XXXXXX)"
port="$(python3 -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')"
# the board's side of the companion check: a stand-in build published to this board's own folder, never the real one
export BOARD_COMPANION_DIR="$scratch/companion"
printf 'PK\003\004 a stand-in, not an app' >"$scratch/stand-in.apk"
"$here/tools/publish" --apk "$scratch/stand-in.apk" --version 9.9.9 --code 999 >/dev/null
python3 "$here/tools/e2e_board.py" "$port" "$scratch" >"$scratch/board.log" 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null; rm -rf "$scratch"' EXIT
for _ in $(seq 50); do curl -s -o /dev/null "http://127.0.0.1:$port/api/control/whoami" && break; sleep 0.2; done
speech=0
curl -s -m 3 -H 'X-Claude-Speech: 1' http://127.0.0.1:8791/health | grep -q '"stt": true' && speech=1
echo "throwaway board on :$port, speech round trip: $([ $speech = 1 ] && echo on || echo skipped)"
cd "$here"
[ -f app/libs/tailnet.aar ] || tools/build-tsnet
BOARD_E2E_URL="http://127.0.0.1:$port/" BOARD_E2E_SPEECH=$speech \
  ./gradlew --no-daemon -q testDebugUnitTest --rerun --tests '*LiveBoardTest*' "$@"
python3 - "$here/app/build/test-results/testDebugUnitTest" <<'EOF'
import glob, sys, xml.etree.ElementTree as ET
for f in glob.glob(sys.argv[1] + "/*LiveBoardTest*.xml"):
    for tc in ET.parse(f).getroot().iter("testcase"):
        st = "FAIL" if tc.find("failure") is not None else "SKIP" if tc.find("skipped") is not None else "PASS"
        print(f"  {st} {tc.get('name')}")
EOF
