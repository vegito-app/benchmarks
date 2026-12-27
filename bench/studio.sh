#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
dir="$PWD"
exec 9>obs-session.lock
flock -n 9 || exit 1
export DISPLAY="${NESTOR_VISIBLE_DISPLAY:-:1}"
capture="${NESTOR_CAPTURE_DISPLAY:-:190}"
[[ "$capture" =~ ^:[0-9]+$ && "$capture" != "$DISPLAY" ]] || exit 2
number=${capture#:}
xdpyinfo >/dev/null
test ! -e "/tmp/.X${number}-lock" && test ! -S "/tmp/.X11-unix/X${number}" || { echo "Display $capture occupied" >&2; exit 1; }
file=$(mktemp "$dir/.auth.XXXXXXXX")
xauth extract "$file" "$DISPLAY"
export XAUTHORITY="$file" XDG_CONFIG_HOME="$dir/config"
xdpyinfo >/dev/null
mcookie | awk -v display="$capture" '{print "add " display " MIT-MAGIC-COOKIE-1 " $0}' | xauth -q
ln -sfn "$file" Xauthority
Xvfb "$capture" -screen 0 1600x900x24 -nolisten tcp -auth "$file" >xvfb.log 2>&1 &
xpid=$!
cleanup() {
  if [[ -n ${opid:-} ]]; then kill "$opid" 2>/dev/null || true; wait "$opid" 2>/dev/null || true; fi
  kill "$xpid" 2>/dev/null || true
  wait "$xpid" 2>/dev/null || true
  rm -f "$file" Xauthority
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
for i in {1..40}; do DISPLAY="$capture" xdpyinfo >/dev/null 2>&1 && break; sleep .2; done
DISPLAY="$capture" xdpyinfo >/dev/null
DISPLAY="$capture" xterm -T nvitop -fa 'DejaVu Sans Mono' -fs 21 -geometry 87x12+0+0 -b 8 -bg '#ffffff' -fg '#102139' \
  -xrm 'XTerm*color1: #ae1427' -xrm 'XTerm*color2: #00633f' -xrm 'XTerm*color3: #844000' \
  -xrm 'XTerm*color4: #123aa1' -xrm 'XTerm*color5: #83168a' -xrm 'XTerm*color6: #005578' \
  -xrm 'XTerm*boldColors: false' -e nvitop --light --monitor compact --readonly --ascii --pid 2147483647 &
mkdir -p "$XDG_CONFIG_HOME/obs-studio/basic/profiles/OBSCheck" "$XDG_CONFIG_HOME/obs-studio/basic/scenes" "$dir/video"
cat > "$XDG_CONFIG_HOME/obs-studio/global.ini" <<'INI'
[General]
FirstRun=true
[Basic]
Profile=OBSCheck
ProfileDir=OBSCheck
SceneCollection=OBSCheck
SceneCollectionFile=OBSCheck
INI
cat > "$XDG_CONFIG_HOME/obs-studio/basic/profiles/OBSCheck/basic.ini" <<INI
[General]
Name=OBSCheck
[Video]
BaseCX=1600
BaseCY=900
OutputCX=1600
OutputCY=900
FPSCommon=10
[Output]
Mode=Simple
[SimpleOutput]
FilePath=$dir/video
RecFormat2=mkv
RecQuality=Small
RecEncoder=x264
[Audio]
MonitoringDeviceId=default
[Hotkeys]
OBSBasic.StartRecording={"bindings":[{"key":"OBS_KEY_F9"}]}
OBSBasic.StopRecording={"bindings":[{"key":"OBS_KEY_F8"}]}
INI
cat > "$XDG_CONFIG_HOME/obs-studio/basic/scenes/OBSCheck.json" <<JSON
{"name":"OBSCheck","current_scene":"Écran test","current_program_scene":"Écran test","scene_order":[{"name":"Écran test"}],"sources":[{"name":"Écran privé $capture","id":"xshm_input","versioned_id":"xshm_input","settings":{"server":"$capture","screen":0,"show_cursor":false,"advanced":true},"mixers":0},{"name":"Écran test","id":"scene","versioned_id":"scene","settings":{"id_counter":1,"items":[{"name":"Écran privé $capture","id":1,"visible":true,"pos":{"x":0,"y":0},"scale":{"x":1,"y":1},"align":5}]},"mixers":0}]}
JSON
export QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json
obs --multi --disable-shutdown-check --profile OBSCheck --collection OBSCheck >obs.log 2>&1 &
opid=$!
echo "$opid" > obs.pid
wait "$opid"
