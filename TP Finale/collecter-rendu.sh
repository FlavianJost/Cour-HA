#!/bin/bash
# Rendu du projet J4-J5 (adapte au lab reel 10.0.10.x) : collecte les fichiers de configuration
# du lab, verifie le dossier rendu/, construit l'archive livraison/projet-<nom>-<prenom>.zip
# et commite le tout dans le depot.
#
# A lancer sur adm, depuis la racine du depot :
#   cd ~/oreade-infra && ./collecter-rendu.sh <nom> <prenom>
#
# Adaptation par rapport au script des annexes (lab 192.168.56.x) :
#   - plan d'adressage reel : adm 10.0.10.61, n1 10.0.10.62, n2 10.0.10.63, VIP 10.0.10.240 ;
#   - les fichiers de n1/n2 sont lus en UNE connexion SSH par noeud (ansible@10.0.10.x, sudo -n),
#     puis decoupes localement : le SSH du lab est lent et une connexion par fichier serait trop longue ;
#   - sur adm, les lectures se font en root (ou via sudo si le script est lance en oreade) ;
#   - aucun secret copie : lignes de mot de passe / PSK masquees, cle authkey de Corosync non lue.
# - Rejouable : config/ et l'archive sont refaits a chaque passage.
# - Ne pousse rien : la commande git push est affichee a la fin.
set -u
[ $# -eq 2 ] || { echo "usage : $0 <nom> <prenom>"; exit 1; }
ID=$(printf '%s-%s' "$1" "$2" | tr 'A-Z ' 'a-z-' | tr -cd 'a-z0-9-')
racine=$(git -c safe.directory="$PWD" rev-parse --show-toplevel 2>/dev/null) || { echo "lancez ce script dans ~/oreade-infra (depot git)"; exit 1; }
cd "$racine" || exit 1
[ -d rendu ] || { echo "dossier rendu/ absent : creez-le et deposez-y vos documents"; exit 1; }

EST_ROOT=0
[ "$(id -u)" -eq 0 ] && EST_ROOT=1
if [ "$EST_ROOT" -eq 1 ]; then
  ADMIN() { bash -c "$*"; }
  ANSIBLE_OREADE() { runuser -u oreade -- bash -lc "cd '$racine' && $*"; }
  GIT() { git -c safe.directory="$racine" -c user.name="Flavian Jost" -c user.email="flavian@oreade.lab" "$@"; }
else
  sudo true || { echo "sudo refuse sur adm"; exit 1; }
  ADMIN() { sudo bash -c "$*"; }
  ANSIBLE_OREADE() { bash -lc "cd '$racine' && $*"; }
  GIT() { git "$@"; }
fi

masque() { sed -E 's/^([[:space:]]*#?[[:space:]]*[A-Za-z_]*([Pp]assword|PSK|[Aa]uthkey)[A-Za-z_]*[[:space:]]*[=:]).*/\1 ***masque***/'; }

# ---------- 1. Fichiers de configuration : adm (local) et n1/n2 (un SSH par noeud) ----------
echo "== Fichiers de configuration"
rm -rf config && mkdir -p config/adm config/n1 config/n2
for f in /etc/hosts /etc/network/interfaces /etc/zabbix/zabbix_server.conf /etc/zabbix/zabbix_agent2.conf \
         /etc/zabbix/nginx.conf /usr/lib/zabbix/alertscripts/notify-file.sh /var/log/zabbix/alerts.log \
         /home/oreade/watch-vip.sh; do
  dest="config/adm$f"
  mkdir -p "$(dirname "$dest")"
  ADMIN "cat $f" 2>/dev/null | masque > "$dest"
  if [ -s "$dest" ]; then echo "  ok      adm:$f"; else rm -f "$dest"; echo "  absent  adm:$f"; fi
done

for h in n1 n2; do
  case "$h" in n1) ip=10.0.10.62 ;; n2) ip=10.0.10.63 ;; esac
  raw="/tmp/collect-$h.raw"
  runuser -u oreade -- ssh -o BatchMode=yes -o ConnectTimeout=25 -o StrictHostKeyChecking=no \
      "ansible@$ip" "sudo -n bash -s" > "$raw" 2>/dev/null <<'EOS'
set +e
for f in /etc/hosts /etc/network/interfaces /etc/corosync/corosync.conf /etc/nginx/nginx.conf \
         /etc/nginx/sites-available/oreade /var/www/oreade/index.html /etc/zabbix/zabbix_agent2.conf \
         /etc/zabbix/zabbix_agent2.d/oreade-cluster.conf /etc/sudoers.d/zabbix-cluster; do
  echo "@@@FILE $f"
  cat "$f" 2>/dev/null
  echo
done
echo "@@@OUT pcs-config.txt"
pcs config 2>&1
echo "@@@OUT pcs-constraint.txt"
pcs constraint --full 2>&1
echo "@@@OUT pcs-status.txt"
pcs status --full 2>&1
echo "@@@OUT quorum.txt"
corosync-cfgtool -s 2>&1; corosync-quorumtool -s 2>&1
echo "@@@OUT ip-addr.txt"
ip -4 -br addr 2>&1
echo "@@@END"
EOS
  if ! grep -q "@@@END" "$raw"; then
    echo "  ERREUR  impossible de lire $h ($ip) par SSH (voir $raw)"; continue
  fi
  awk -v dest="config/$h" -v h="$h" '
    function entete(n) {
      if (n == "pcs-config.txt") return "$ pcs config";
      if (n == "pcs-constraint.txt") return "$ pcs constraint --full";
      if (n == "pcs-status.txt") return "$ pcs status --full";
      if (n == "quorum.txt") return "$ corosync-cfgtool -s ; corosync-quorumtool -s";
      if (n == "ip-addr.txt") return "$ ip -4 -br addr";
      return "$ " n;
    }
    /^@@@FILE / { mode="file"; name=substr($0,10); sub(/^\//,"",name); d=name; sub(/\/[^\/]*$/,"",d); system("mkdir -p \"" dest "/" d "\""); next }
    /^@@@OUT /  { mode="out"; name=substr($0,8); print entete(name) > (dest "/" name); next }
    /^@@@END/   { mode=""; next }
    mode=="file" { print > (dest "/" name) }
    mode=="out"  { print > (dest "/" name) }
  ' "$raw"
  for f in "$raw.files"; do :; done
  find "config/$h" -type f | while read -r f; do
    masque < "$f" > "$f.tmp" && mv "$f.tmp" "$f"
    case "$f" in */pcs-config.txt|*/pcs-constraint.txt|*/pcs-status.txt|*/quorum.txt|*/ip-addr.txt) ;; *)
      [ -s "$f" ] || { rm -f "$f"; } ;;
    esac
  done
  rm -f "$raw"
  ( cd "config/$h" && find . -type f | sort | while read -r f; do
      g=${f#./}; case "$g" in *.txt) continue ;; esac
      echo "  ok      $h:/$g"; done )
done

# ---------- 2. Etat du cluster et du service ----------
echo "== Etat du cluster et du service"
{ echo '$ curl -s --max-time 3 http://10.0.10.240/health; echo; date "+%F %T"'
  ADMIN "curl -s --max-time 3 http://10.0.10.240/health; echo; date '+%F %T'" 2>&1; } | masque > config/adm/etat-final.txt
echo "  ok      adm: etat-final.txt"
{ echo '$ git log --oneline'; GIT log --oneline; } > config/adm/git-log.txt
{ echo '$ ansible-playbook site.yml --check'; ANSIBLE_OREADE "ansible-playbook site.yml --check 2>&1 | tail -6"; } > config/adm/conformite-check.txt
echo "  ok      adm: git log, ansible-playbook site.yml --check"

# ---------- 3. Controle du dossier rendu/ ----------
echo "== Controle du dossier rendu/"
manque=0
for f in tp4-install.txt tp4-agents.txt tp4-alerts.log tp4-reponses.md projet-controle.md projet-runbook.md \
         tp5-ORE-2041.md tp5-ORE-2042.md tp5-ORE-2043.md tp5-postmortem-ORE-2042.md; do
  if [ -s "rendu/$f" ]; then echo "  ok      rendu/$f"; else echo "  MANQUE  rendu/$f"; manque=$((manque + 1)); fi
done
n=$(find rendu/captures -type f 2>/dev/null | wc -l)
echo "  $( [ "$n" -gt 0 ] && echo 'ok    ' || echo 'MANQUE') rendu/captures/ ($n fichier(s))"

# ---------- 4. Archive ----------
echo "== Archive"
mkdir -p livraison
zip=livraison/projet-$ID.zip
python3 - "$zip" <<'PY'
import os, sys, zipfile
out = sys.argv[1]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for base, dirs, files in os.walk("."):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "livraison"))
        for f in sorted(files):
            p = os.path.relpath(os.path.join(base, f))
            z.write(p, os.path.join(os.path.basename(out)[:-4], p))
print(f"  {out} : {len(z.namelist())} fichiers, {os.path.getsize(out) // 1024} Ko")
PY
taille=$(du -m "$zip" | cut -f1)
[ "$taille" -lt 50 ] || echo "  ATTENTION : archive de $taille Mo, reduisez les captures (limite des forges : 100 Mo par fichier)"

# ---------- 5. Commit ----------
echo "== Commit"
GIT add -A && GIT add -f rendu config livraison
GIT commit -qm "Rendu projet J4-J5 : $ID" && GIT log --oneline -1 || echo "  rien de nouveau a commiter"
[ "$EST_ROOT" -eq 1 ] && chown -R oreade:oreade "$racine"
[ "$manque" -eq 0 ] || echo "ATTENTION : $manque fichier(s) manquant(s) dans rendu/"
echo "Derniere etape : git push   (depot distant prive, formateur invite : voir l'enonce)"
