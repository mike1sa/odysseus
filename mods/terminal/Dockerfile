FROM tsl0922/ttyd:latest

# ttyd base image is Ubuntu 24.04 and already ships ttyd 1.7.7 at /usr/bin/ttyd.
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      tmux openssh-client less curl vim-tiny procps iproute2 ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# uid/gid 1000 matches the host "game" user, so the mounted SSH keys (0600)
# stay readable and any files written into a volume are host-owned.

COPY motd.sh /usr/local/bin/ody-motd
COPY entrypoint.sh /usr/local/bin/ody-entrypoint
COPY ody-start.sh /usr/local/bin/ody-start
RUN chmod 0755 /usr/local/bin/ody-motd /usr/local/bin/ody-entrypoint /usr/local/bin/ody-start

ENV HOME=/home/ubuntu
WORKDIR /home/ubuntu

USER ubuntu
ENTRYPOINT ["/usr/local/bin/ody-entrypoint"]
CMD ["ttyd", "-W", "bash"]
