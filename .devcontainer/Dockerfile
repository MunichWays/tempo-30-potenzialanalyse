FROM mcr.microsoft.com/devcontainers/base:ubuntu

RUN apt-get update && apt-get install -y --no-install-recommends \
    iptables ipset iproute2 dnsutils jq curl \
    && rm -rf /var/lib/apt/lists/*

# vscode darf als root nur noch das Firewall-Skript starten
RUN mkdir -p /home/vscode/.claude \
    && chown vscode:vscode /home/vscode/.claude \
    && echo "vscode ALL=(root) NOPASSWD: /usr/local/bin/tempo30-firewall.sh" > /etc/sudoers.d/vscode \
    && chmod 0440 /etc/sudoers.d/vscode

COPY managed-settings.json /etc/claude-code/managed-settings.json
COPY allowed-domains.txt /etc/allowed-domains.txt
# Eigener Name: das Claude-Feature überschreibt /usr/local/bin/init-firewall.sh
COPY init-firewall.sh /usr/local/bin/tempo30-firewall.sh

# Windows-Zeilenenden entfernen
RUN sed -i 's/\r$//' /usr/local/bin/tempo30-firewall.sh \
    && chmod 755 /usr/local/bin/tempo30-firewall.sh