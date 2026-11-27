# Helpers for the rec_*.sh e2e scripts (sourced after $HARNESS/lib.sh and core_lib.sh).
#
# pw_start: a private PipeWire + WirePlumber (+ pipewire-pulse) for this run only. They live in
# the run's own XDG_RUNTIME_DIR (sockets $XDG_RUNTIME_DIR/pipewire-0, pulse/native), own config
# ($XDG_CONFIG_HOME = run dir) and own state dir, on the run's private D-Bus session. WirePlumber
# runs a profile with every hardware monitor (ALSA, Bluetooth, V4L2/libcamera), device
# reservation, logind and state saving disabled, so it never touches real devices or the user's
# PipeWire. Only processes started here are killed by pw_stop.
REC_MOD="file://$MACSHOT_ROOT/extension/recorder.js"
pw_start() {
  export XDG_STATE_HOME=$WORK/state PIPEWIRE_RUNTIME_DIR=$XDG_RUNTIME_DIR PULSE_RUNTIME_PATH=$XDG_RUNTIME_DIR/pulse
  case "$XDG_RUNTIME_DIR" in /run/user/*) echo "ABORT: real runtime dir"; exit 1;; esac
  mkdir -p $XDG_STATE_HOME $XDG_CONFIG_HOME/wireplumber/wireplumber.conf.d
  cat > $XDG_CONFIG_HOME/wireplumber/wireplumber.conf.d/90-macshot-test.conf <<'CONF'
wireplumber.profiles = {
  macshot-test = {
    inherits = [ main, mixin.systemwide-session, mixin.stateless ]
    hardware.audio = disabled
    hardware.bluetooth = disabled
    hardware.video-capture = disabled
    support.snapd-permission-prompting = disabled
  }
}
CONF
  pipewire > $WORK/pipewire.log 2>&1 & echo $! > $WORK/pw.pids
  for i in $(seq 1 30); do [ -S $XDG_RUNTIME_DIR/pipewire-0 ] && break; nap 0.1; done
  wireplumber -p macshot-test > $WORK/wireplumber.log 2>&1 & echo $! >> $WORK/pw.pids
  pipewire-pulse > $WORK/pipewire-pulse.log 2>&1 & echo $! >> $WORK/pw.pids
  for i in $(seq 1 30); do [ -S $XDG_RUNTIME_DIR/pulse/native ] && break; nap 0.1; done
  nap 1
  echo "pipewire: socket=$( [ -S $XDG_RUNTIME_DIR/pipewire-0 ] && echo yes || echo no) pulse=$( [ -S $XDG_RUNTIME_DIR/pulse/native ] && echo yes || echo no) pids=$(tr '\n' ' ' < $WORK/pw.pids)"
}
pw_stop() { [ -f $WORK/pw.pids ] && kill $(cat $WORK/pw.pids) 2>/dev/null; true; }
# duration + streams of a recording: "dur=3.02 video=1920x1200 audio=opus"
probe() { ffprobe -v error -show_entries format=duration:stream=codec_type,codec_name,width,height -of json "$1" 2>&1 | python3 -c "
import sys,json
try: d=json.load(sys.stdin)
except Exception as e: print('probe failed'); sys.exit()
s=d.get('streams',[]); v=[x for x in s if x['codec_type']=='video']; a=[x for x in s if x['codec_type']=='audio']
print('dur=%s video=%s audio=%s' % (d.get('format',{}).get('duration'), (v[0]['codec_name']+' %dx%d'%(v[0]['width'],v[0]['height'])) if v else 'none', a[0]['codec_name'] if a else 'none'))"; }
# rec_new: build a Recorder from the live extension's settings into globalThis.__rec, with state log.
rec_new() {
  Ev "if(!globalThis.__warnHooked){globalThis.__warnHooked=true; globalThis.__warns=[]; for (const k of ['warn','error','log']){const o=console[k].bind(console); console[k]=(...a)=>{__warns.push(k+': '+a.map(String).join(' ')); o(...a);};}} 'ok'" >/dev/null
  Ev "globalThis.__recLog=[]; globalThis.__recErr=''; import('$REC_MOD').then(m=>{ globalThis.__recMod=m; const ext=Main.extensionManager.lookup('macshot@fineanmol').stateObj; globalThis.__rec?.destroy(); globalThis.__rec=new m.Recorder({extension: ext, settings: ext.macshotSettings, tempDir: '$WORK/rectmp', onStateChanged: s=>__recLog.push(s)}); globalThis.__recReady='ok'; }).catch(e=>{globalThis.__recReady='ERR '+e+' '+e.stack}); 'ok'" >/dev/null
  for i in $(seq 1 20); do nap 0.2; r=$(Ev "String(globalThis.__recReady)"); [ "$r" != undefined ] && break; done; echo "recorder: $r"
}
# rec_call 'start({monitor:0})' : run an async Recorder call, wait for it, print result/error
rec_call() {
  Ev "globalThis.__res='pending'; __rec.$1.then(v=>{globalThis.__res='ok '+v}).catch(e=>{globalThis.__res='ERR '+e.message}); 'ok'" >/dev/null
  for i in $(seq 1 ${2:-100}); do nap 0.2; r=$(Ev "String(globalThis.__res)"); [ "$r" != pending ] && break; done; echo "$1 -> $r"
}
warns() { Ev "JSON.stringify(globalThis.__warns ?? [])"; }
