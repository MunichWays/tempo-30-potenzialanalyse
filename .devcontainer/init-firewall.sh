#!/bin/bash
set -euo pipefail
LISTE=/etc/allowed-domains.txt

# Alte Regeln entfernen
iptables -F
ipset destroy allowed 2>/dev/null || true
ipset create allowed hash:net

# GitHub nutzt viele wechselnde Adressen und veröffentlicht sie selbst
github=$(curl -fsS --connect-timeout 10 https://api.github.com/meta) \
    || { echo "FEHLER: GitHub nicht erreichbar"; exit 1; }
for netz in $(jq -r '(.web + .api + .git)[] | select(contains(":") | not)' <<< "$github"); do
    ipset -exist add allowed "$netz"
done

# Domains aus der Liste (Kommentare und Windows-Zeilenenden ignorieren)
for domain in $(tr -d '\r' < "$LISTE" | sed 's/#.*//'); do
    ips=$(dig +noall +answer A "$domain" | awk '$4 == "A" {print $5}')
    [ -n "$ips" ] || { echo "WARNUNG: $domain nicht auflösbar, übersprungen"; continue; }
    for ip in $ips; do ipset -exist add allowed "$ip"; done
    echo "erlaubt: $domain"
done

# Erlauben: intern, DNS, Antworten, Liste. Alles andere sperren.
iptables -A INPUT  -i lo -j ACCEPT
iptables -A OUTPUT -o lo -j ACCEPT
iptables -A INPUT  -m state --state ESTABLISHED,RELATED -j ACCEPT
iptables -A OUTPUT -m state --state ESTABLISHED,RELATED -j ACCEPT
iptables -A OUTPUT -p udp --dport 53 -j ACCEPT
iptables -A OUTPUT -p tcp --dport 443 -m set --match-set allowed dst -j ACCEPT
iptables -A OUTPUT -j REJECT --reject-with icmp-admin-prohibited
iptables -P INPUT DROP
iptables -P FORWARD DROP
iptables -P OUTPUT DROP

# IPv6 komplett sperren, falls vorhanden
if [ -e /proc/net/if_inet6 ]; then
    ip6tables -F
    ip6tables -A INPUT  -i lo -j ACCEPT
    ip6tables -A OUTPUT -o lo -j ACCEPT
    ip6tables -P INPUT DROP
    ip6tables -P FORWARD DROP
    ip6tables -P OUTPUT DROP
fi

# Gegenprobe
if curl -s --connect-timeout 5 https://example.com >/dev/null; then
    echo "FEHLER: example.com ist erreichbar, Firewall wirkt nicht"; exit 1
fi
echo "Firewall aktiv"