#!/usr/bin/env python3
"""Synchronisation idempotente de la supervision OreadeTrack dans Zabbix (API JSON-RPC).

Utilise par le role Ansible zabbix_config (bonus 3).
- Variables d'environnement : ZBX_API, ZBX_USER, ZBX_PASSWORD.
- --check : calcule les ecarts sans rien ecrire (utilise par ansible-playbook --check).
- --apply : applique les ecarts.
- Sortie : lignes "CHANGE ..." puis "RESULT changed=<n>" (0 = deja conforme).
"""
import json
import os
import sys
import urllib.error
import urllib.request

API = os.environ.get("ZBX_API", "http://10.0.10.61:8080/api_jsonrpc.php")
USER = os.environ.get("ZBX_USER", "Admin")
PASSWORD = os.environ.get("ZBX_PASSWORD", "")
DRY = "--apply" not in sys.argv
TOKEN = None
CHANGES = []

GROUP = "OreadeTrack"
TEMPLATE = "Linux by Zabbix agent"
HOSTS = [
    {"host": "adm", "ip": "10.0.10.61"},
    {"host": "n1", "ip": "10.0.10.62"},
    {"host": "n2", "ip": "10.0.10.63"},
]
DESC_VIP = "Controle simple depuis adm : 1 si le port 80 de la VIP 10.0.10.240 accepte une connexion TCP."
DESC_NODES = "Nombre de noeuds Online vus par Pacemaker (pcs status), cle maison de l'agent."
DESC_LOCAL = "1 si ce noeud porte la VIP 10.0.10.240, 0 sinon, cle maison de l'agent."
DESC_ACTIVE = "Noeud qui porte la VIP 10.0.10.240 : 1 = n1, 2 = n2. Calcule depuis cluster.vip.local de n1. Fiable seulement si la VIP est portee par exactement un noeud ; en double portage ou absence de VIP, la valeur peut etre trompeuse."
ITEMS = [
    {"host": "adm", "key_": "net.tcp.service[http,10.0.10.240,80]", "name": "OreadeTrack - VIP joignable (TCP 80)",
     "type": 3, "delay": "30s", "value_type": 3, "units": "", "params": "", "history": "7d", "trends": "365d",
     "description": DESC_VIP},
    {"host": "n1", "key_": "cluster.nodes.online", "name": "Cluster - noeuds en ligne (vu par n1)",
     "type": 0, "delay": "30s", "value_type": 3, "units": "", "params": "", "history": "30d", "trends": "365d",
     "description": DESC_NODES},
    {"host": "n1", "key_": "cluster.vip.local", "name": "Cluster - porteur de la VIP (n1)",
     "type": 0, "delay": "30s", "value_type": 3, "units": "", "params": "", "history": "30d", "trends": "365d",
     "description": DESC_LOCAL},
    {"host": "n2", "key_": "cluster.nodes.online", "name": "Cluster - noeuds en ligne (vu par n2)",
     "type": 0, "delay": "30s", "value_type": 3, "units": "", "params": "", "history": "30d", "trends": "365d",
     "description": DESC_NODES},
    {"host": "n2", "key_": "cluster.vip.local", "name": "Cluster - porteur de la VIP (n2)",
     "type": 0, "delay": "30s", "value_type": 3, "units": "", "params": "", "history": "30d", "trends": "365d",
     "description": DESC_LOCAL},
    {"host": "adm", "key_": "oreade.active.node", "name": "OreadeTrack - noeud actif (1 = n1, 2 = n2)",
     "type": 15, "delay": "30s", "value_type": 3, "units": "", "params": "2-last(/n1/cluster.vip.local)",
     "history": "90d", "trends": "365d", "description": DESC_ACTIVE},
]
TRIGGERS = [
    {"description": "OreadeTrack - VIP indisponible", "priority": 5,
     "expression": "last(/adm/net.tcp.service[http,10.0.10.240,80])=0",
     "comments": "Plus aucune reponse HTTP sur la VIP 10.0.10.240. Fiche : projet-runbook.md."},
    {"description": "OreadeTrack - cluster degrade", "priority": 4,
     "expression": "min(/n1/cluster.nodes.online,3m)<2 or min(/n2/cluster.nodes.online,3m)<2",
     "comments": "Au moins une mesure de la fenetre de 3 min indique moins de 2 noeuds en ligne (min). Fiche : projet-runbook.md."},
    {"description": "OreadeTrack - split-brain suspecte", "priority": 5,
     "expression": "last(/n1/cluster.vip.local)+last(/n2/cluster.vip.local)<>1",
     "comments": "Le nombre de porteurs de la VIP n'est pas 1 (2 = split-brain, 0 = aucun porteur). Fiche : projet-runbook.md."},
    {"description": "OreadeTrack - agent n1 injoignable", "priority": 4,
     "expression": "nodata(/n1/agent.ping,3m)=1",
     "comments": "Aucune donnee de l'agent Zabbix de n1 depuis 3 min. Fiche : projet-runbook.md."},
    {"description": "OreadeTrack - agent n2 injoignable", "priority": 4,
     "expression": "nodata(/n2/agent.ping,3m)=1",
     "comments": "Aucune donnee de l'agent Zabbix de n2 depuis 3 min. Fiche : projet-runbook.md."},
    {"description": "OreadeTrack - page lente (temps de reponse > 1 s)", "priority": 3,
     "expression": "min(/adm/web.test.time[oreade_health,health,resp],1m)>1",
     "comments": "La page /health repond mais le temps de reponse minimal observe dans la fenetre d'1 min depasse 1 s (controle concu 4.1)."},
    {"description": "OreadeTrack - bascule de la VIP", "priority": 2,
     "expression": "last(/n2/cluster.vip.local)=1 and last(/n1/cluster.vip.local)=0",
     "deps": ["OreadeTrack - VIP indisponible", "OreadeTrack - split-brain suspecte"],
     "comments": "La VIP est passee sur n2. Fiche : projet-runbook.md."},
    {"description": "OreadeTrack - disque n1 plein (> 90 %)", "priority": 4,
     "expression": "last(/n1/vfs.fs.dependent.size[/,pused])>90",
     "comments": "Espace disque utilise sur / de n1 depasse 90 %. Alerte prioritaire, sans dependance. Liberer de l'espace ou escalader."},
    {"description": "OreadeTrack - disque n2 plein (> 90 %)", "priority": 4,
     "expression": "last(/n2/vfs.fs.dependent.size[/,pused])>90",
     "comments": "Espace disque utilise sur / de n2 depasse 90 %. Alerte prioritaire, sans dependance. Liberer de l'espace ou escalader."},
    {"description": "OreadeTrack - disque n1 presque plein (> 80 %)", "priority": 2,
     "expression": "last(/n1/vfs.fs.dependent.size[/,pused])>80",
     "deps": ["OreadeTrack - disque n1 plein (> 90 %)"],
     "comments": "Espace disque utilise sur / de n1 depasse 80 %. Warning dependant du High n1 (> 90 %), masque quand le High est en probleme. Verifier df -h."},
    {"description": "OreadeTrack - disque n2 presque plein (> 80 %)", "priority": 2,
     "expression": "last(/n2/vfs.fs.dependent.size[/,pused])>80",
     "deps": ["OreadeTrack - disque n2 plein (> 90 %)"],
     "comments": "Espace disque utilise sur / de n2 depasse 80 %. Warning dependant du High n2 (> 90 %), masque quand le High est en probleme. Verifier df -h."},
]
WEB = {"name": "oreade_health", "delay": "30s", "retries": "1",
       "step": {"name": "health", "url": "http://10.0.10.240/health", "status_codes": "200", "required": "ok", "no": 1}}


def call(method, params=None, auth=True):
    global TOKEN
    body = {"jsonrpc": "2.0", "method": method, "params": params or {}, "id": 1}
    if auth and TOKEN:
        body["auth"] = TOKEN
    req = urllib.request.Request(API, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json-rpc"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            out = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        out = json.loads(e.read().decode("utf-8"))
    if "error" in out:
        raise RuntimeError(f"{method}: {out['error']}")
    return out["result"]


def mark(msg):
    CHANGES.append(msg)
    print("CHANGE", msg)


def norm(expr):
    return "".join(str(expr).split())


def main():
    global TOKEN
    TOKEN = call("user.login", {"username": USER, "password": PASSWORD}, auth=False)
    mode = "check" if DRY else "apply"
    print(f"MODE {mode}")

    # ---- groupe d'hotes
    g = call("hostgroup.get", {"output": ["groupid"], "filter": {"name": GROUP}})
    if g:
        gid = g[0]["groupid"]
    elif DRY:
        mark(f"hostgroup {GROUP} a creer")
        gid = None
    else:
        gid = call("hostgroup.create", {"name": GROUP})["groupids"][0]
        mark(f"hostgroup {GROUP} cree ({gid})")

    # ---- modele
    tpl = call("template.get", {"output": ["templateid"], "filter": {"host": TEMPLATE}})
    if not tpl:
        raise SystemExit(f"template '{TEMPLATE}' introuvable dans Zabbix")
    tid = tpl[0]["templateid"]

    # ---- hotes
    hostids, ifaceids = {}, {}
    for spec in HOSTS:
        h = call("host.get", {
            "output": ["hostid", "host"], "filter": {"host": spec["host"]},
            "selectInterfaces": ["interfaceid", "ip", "port", "main", "type", "useip"],
            "selectGroups": ["groupid"], "selectParentTemplates": ["templateid"],
        })
        if not h:
            mark(f"hote {spec['host']} a creer")
            if DRY:
                continue
            r = call("host.create", {
                "host": spec["host"], "name": spec["host"],
                "groups": [{"groupid": gid}],
                "templates": [{"templateid": tid}],
                "interfaces": [{"type": 1, "main": 1, "useip": 1, "ip": spec["ip"], "dns": "", "port": "10050"}],
            })
            hostids[spec["host"]] = r["hostids"][0]
            continue
        h = h[0]
        hostids[spec["host"]] = h["hostid"]
        ifs = [i for i in h["interfaces"] if i["type"] == "1" and i["main"] == "1"]
        if ifs:
            ifaceids[spec["host"]] = ifs[0]["interfaceid"]
        groups = sorted(x["groupid"] for x in h.get("groups", []))
        tpls = sorted(x["templateid"] for x in h.get("parentTemplates", []))
        need_group = gid is not None and gid not in groups
        need_tpl = tid not in tpls
        need_iface = not ifs or ifs[0]["ip"] != spec["ip"] or ifs[0]["port"] != "10050"
        if need_group or need_tpl or need_iface:
            mark(f"hote {spec['host']} a mettre a jour (groupe/modele/interface)")
            if not DRY:
                data = {"hostid": h["hostid"]}
                if need_group:
                    data["groups"] = [{"groupid": g} for g in set(groups + ([gid] if gid else []))]
                if need_tpl:
                    data["templates"] = [{"templateid": t} for t in set(tpls + [tid])]
                if need_iface:
                    data["interfaces"] = [{"interfaceid": ifs[0]["interfaceid"] if ifs else None,
                                           "type": 1, "main": 1, "useip": 1, "ip": spec["ip"], "dns": "", "port": "10050"}]
                    if ifs and not data["interfaces"][0]["interfaceid"]:
                        data["interfaces"][0].pop("interfaceid")
                call("host.update", data)

    # ---- elements de supervision (items)
    itemfields = ["name", "type", "delay", "value_type", "units", "params", "history", "trends", "description"]
    for spec in ITEMS:
        hid = hostids.get(spec["host"])
        if not hid:
            mark(f"item {spec['host']}:{spec['key_']} a creer (hote absent en mode check)")
            continue
        it = call("item.get", {"output": ["itemid"] + itemfields, "hostids": hid, "filter": {"key_": spec["key_"]}})
        if not it:
            mark(f"item {spec['host']}:{spec['key_']} a creer")
            if not DRY:
                data = {k: spec[k] for k in itemfields if k in spec}
                data.update({"hostid": hid, "key_": spec["key_"]})
                if spec["type"] == 0:
                    data["interfaceid"] = ifaceids.get(spec["host"], "0")
                call("item.create", data)
            continue
        cur = it[0]
        diffs = [f for f in itemfields if f in spec and str(cur.get(f, "")) != str(spec[f])]
        if diffs:
            mark(f"item {spec['host']}:{spec['key_']} a mettre a jour ({','.join(diffs)})")
            if not DRY:
                data = {"itemid": cur["itemid"]}
                data.update({f: spec[f] for f in diffs})
                call("item.update", data)

    # ---- scenario web oreade_health
    w = call("httptest.get", {"output": ["httptestid", "name", "delay", "retries"], "filter": {"name": WEB["name"]},
                              "selectSteps": ["stepid", "name", "url", "status_codes", "required", "no"]})
    if not w:
        mark(f"scenario web {WEB['name']} a creer")
        if not DRY:
            call("httptest.create", {"name": WEB["name"], "delay": WEB["delay"], "retries": WEB["retries"],
                                     "steps": [WEB["step"]]})
    else:
        w = w[0]
        st = w["steps"][0] if w.get("steps") else {}
        diff = []
        if w["delay"] != WEB["delay"]:
            diff.append("delay")
        if w["retries"] != WEB["retries"]:
            diff.append("retries")
        for k in ("url", "status_codes", "required", "name"):
            if str(st.get(k, "")) != str(WEB["step"][k]):
                diff.append(k)
        if diff:
            mark(f"scenario web {WEB['name']} a mettre a jour ({','.join(diff)})")
            if not DRY:
                step = dict(WEB["step"])
                if st.get("stepid"):
                    step["stepid"] = st["stepid"]
                call("httptest.update", {"httptestid": w["httptestid"], "delay": WEB["delay"],
                                         "retries": WEB["retries"], "steps": [step]})

    # ---- declencheurs
    trigids = {}
    for t in TRIGGERS:
        res = call("trigger.get", {"output": ["triggerid", "description", "priority", "expression", "comments"], "filter": {"description": t["description"]},
                                   "expandExpression": True, "selectDependencies": ["triggerid"]})
        data = {"description": t["description"], "expression": t["expression"], "priority": t["priority"],
                "comments": t["comments"]}
        dep_ids = []
        for d in t.get("deps", []):
            if trigids.get(d):
                dep_ids.append(trigids[d])
        if dep_ids:
            data["dependencies"] = [{"triggerid": x} for x in dep_ids]
        if not res:
            mark(f"declencheur '{t['description']}' a creer")
            if DRY:
                trigids[t["description"]] = None
                continue
            tid_new = call("trigger.create", data)["triggerids"][0]
            trigids[t["description"]] = tid_new
            continue
        cur = res[0]
        trigids[t["description"]] = cur["triggerid"]
        curdeps = sorted(d["triggerid"] for d in cur.get("dependencies", []))
        diffs = []
        if norm(cur["expression"]) != norm(t["expression"]):
            diffs.append("expression")
        if str(cur["priority"]) != str(t["priority"]):
            diffs.append("priorite")
        if str(cur.get("comments", "")) != str(t["comments"]):
            diffs.append("commentaire")
        if curdeps != sorted(dep_ids):
            diffs.append("dependance")
        if diffs:
            mark(f"declencheur '{t['description']}' a mettre a jour ({','.join(diffs)})")
            if not DRY:
                upd = {"triggerid": cur["triggerid"], **data}
                if "dependencies" not in data:
                    upd["dependencies"] = []
                call("trigger.update", upd)

    call("user.logout", {})
    print(f"RESULT changed={len(CHANGES)}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print("ERREUR:", e, file=sys.stderr)
        sys.exit(1)
