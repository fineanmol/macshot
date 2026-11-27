source $HARNESS/lib.sh
E "global.context.unsafe_mode"
E "Main.layoutManager.monitors.map(m=>[m.x,m.y,m.width,m.height,m.geometry_scale].join(',')).join(' | ')"
E "Main.extensionManager.lookup('macshot@fineanmol').state"
