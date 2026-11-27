# Probe: can the isolated session record with a private PipeWire?
source $HARNESS/lib.sh; source $HARNESS/core_lib.sh; source $HARNESS/rec_lib.sh
setup_input >/dev/null; wait_ready
pw_start
pw-cli ls Node 2>&1 | grep -E "node.name|media.class" | head
rec_new
GS show-thumbnail false
rec_call 'start({monitor:0})'
Ev "JSON.stringify({state: __rec.state, log: __recLog, path: __rec.lastPath})"
nap 3
rec_call 'stop()'
Ev "JSON.stringify({state: __rec.state, log: __recLog, err: String(__rec.lastError)})"
ls -la $WORK/Desktop $WORK/rectmp 2>&1
for f in $WORK/Desktop/*; do echo "$f"; probe "$f"; done
pw_stop
