FROM ubuntu:26.04 AS tools

RUN --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    bc bison build-essential ca-certificates curl e2fsprogs file flex g++-multilib \
    gcc-multilib git git-lfs gnupg gperf imagemagick lib32readline-dev lib32z1-dev \
    libelf-dev libncurses-dev libssl-dev libxml2-utils lz4 lzop \
    openssh-client pngcrush python-is-python3 python3 repo rsync schedtool \
    squashfs-tools unzip xz-utils xsltproc zip zlib1g-dev \
    && apt-get clean

RUN install -d -o ubuntu -g ubuntu /src /output /work
ENV HOME=/home/ubuntu LANG=C.UTF-8 GIT_TERMINAL_PROMPT=0

FROM tools
LABEL org.opencontainers.image.source="https://github.com/xantu/zenfone6-lineageos-builder"
COPY default.xml ReceiverCompat.smali build.sh docker-build.sh extract-stock.py patch-motor.py port.py /opt/i01wd/
COPY integrate-gapps.py release_keys.py LICENSE /opt/i01wd/
COPY patches/ /opt/i01wd/patches/
WORKDIR /src
ENTRYPOINT ["bash", "/opt/i01wd/docker-build.sh"]
