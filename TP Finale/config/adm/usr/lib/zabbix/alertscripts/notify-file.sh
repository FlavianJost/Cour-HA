#!/bin/bash
# Media type Zabbix "Oreade - Fichier local" : ecrit chaque alerte dans /var/log/zabbix/alerts.log
# Appele par le serveur Zabbix (utilisateur zabbix) avec 3 arguments :
#   $1 destinataire  $2 sujet  $3 message
LOG=/var/log/zabbix/alerts.log
ts=$(date -u '+%Y-%m-%d %H:%M:%S UTC')
{
  printf '%s | %s | %s\n' "$ts" "${1:-?}" "${2:-?}"
  printf '%s\n' "${3:-}"
  printf '%s\n' '---'
} >> "$LOG"
