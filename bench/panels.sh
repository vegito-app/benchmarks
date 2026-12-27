#!/usr/bin/env bash
# Private Xvfb only. Compact btop columns omit command arguments. Keep GPU process lists hidden.
set -euo pipefail
: "${XDG_CONFIG_HOME:?}"
[[ "$DISPLAY" == "${NESTOR_CAPTURE_DISPLAY:-:190}" && "$DISPLAY" != "${NESTOR_VISIBLE_DISPLAY:-:1}" ]]
light=(-fa "DejaVu Sans Mono" -fs 10.5 -b 7 -bw 0 -bg '#ffffff' -fg '#102139'
  -xrm 'XTerm*color1: #ae1427' -xrm 'XTerm*color2: #00633f' -xrm 'XTerm*color3: #844000'
  -xrm 'XTerm*color4: #123aa1' -xrm 'XTerm*color5: #83168a' -xrm 'XTerm*color6: #005578'
  -xrm 'XTerm*boldColors: false')
mkdir -p "$XDG_CONFIG_HOME/btop"
cat > "$XDG_CONFIG_HOME/btop/btop.conf" <<'CONF'
color_theme = "flat-remix-light"
theme_background = False
shown_boxes = "cpu mem net proc"
proc_sorting = "cpu lazy"
proc_tree = False
proc_per_core = False
proc_mem_bytes = True
show_disks = True
show_swap = True
swap_disk = True
disks_filter = "/nonexistent"
net_auto = True
show_battery = False
clock_format = ""
update_ms = 1000
CONF
xterm -T btop "${light[@]}" -geometry 87x24+0+0 -e btop --utf-force &
xterm -T nvitop "${light[@]}" -geometry 87x12+804+0 -e nvitop --light --monitor compact --readonly --ascii --pid 2147483647 &
xterm -T nvtop "${light[@]}" -geometry 87x24+804+454 -e nvtop -P -d 10 -c "$XDG_CONFIG_HOME/nvtop.ini" &
# Use the area below the GPU rows for large readings instead of process names.
xterm -T watts -fa 'DejaVu Sans Mono' -fs 23 -geometry 40x5+804+230 -b 13 -bw 0 \
  -bg '#eef6ff' -fg '#102139' -e bash -c '
    printf "\033[?25l"
    export LC_NUMERIC=C
    nvidia-smi --id=0 --query-gpu=power.draw,power.limit,utilization.gpu,temperature.gpu --format=csv,noheader,nounits -l 1 |
    while IFS=, read -r draw cap usage temp; do
      printf "\033[H\n  GPU   %6.2f W / %.0f W\033[K\n\n  Charge %3d %%      %2d °C\033[K" "$draw" "$cap" "$usage" "$temp"
    done
  ' &
