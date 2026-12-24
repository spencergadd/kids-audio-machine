-- Only send sound over Bluetooth. Otherwise an Echo treats this machine as its speaker.
bluez_monitor.properties["bluez5.roles"] = "[ a2dp_source ]"
