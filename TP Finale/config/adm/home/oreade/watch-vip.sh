#!/bin/bash
# Sonde la VIP toutes les 0,5 s et affiche : horodatage, code HTTP, noeud qui repond.
VIP="${1:-10.0.10.240}"
while true; do
    ts=$(date +%H:%M:%S.%3N)
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 1 "http://${VIP}/health" 2>/dev/null)
    node=$(curl -s --max-time 1 "http://${VIP}/" 2>/dev/null | sed -n 's:.*<strong>\(.*\)</strong>.*:\1:p')
    printf '%s %s %s\n' "$ts" "${code:-000}" "${node:-aucun}"
    sleep 0.5
done
