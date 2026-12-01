#!/bin/sh
set -eu

cd /opt/yacy_search_server
settings=DATA/SETTINGS
config="$settings/yacy.conf"
mkdir -p "$settings"
touch "$config"

# Apply the demo settings before YaCy initializes its network and index.
temporary=$(mktemp "$settings/yacy.conf.XXXXXX")
trap 'rm -f "$temporary"' EXIT
awk -F= '
    {
        key = $1
        gsub(/[[:space:]]/, "", key)
        if (key != "network.unit.definition" &&
            key != "allowDistributeIndex" &&
            key != "allowReceiveIndex" &&
            key != "allowReceiveIndex.search") print
    }
' "$config" > "$temporary"
cat >> "$temporary" <<'CONFIG'
network.unit.definition=defaults/yacy.network.intranet.unit
allowDistributeIndex=false
allowReceiveIndex=false
allowReceiveIndex.search=false
CONFIG
mv "$temporary" "$config"
trap - EXIT

exec /bin/sh ./startYACY.sh -f
