#!/bin/sh
# The client certificates that let a device reach SportsTools on the server (README.md,
# Hosting). Caddy refuses any device without one, before a request reaches the service.
#
# Run it on your own computer, never on the server. It needs openssl (Git Bash has it).
#
#   deploy/client-certs.sh ca DIR             once: the CA, in DIR (ca.key and client-ca.pem)
#   deploy/client-certs.sh device DIR NAME    for each device: DIR/NAME.p12, to install on it
#
# Copy DIR/client-ca.pem, and only that, to deploy/caddy/ in the server's copy of this
# repository. Keep DIR outside the repository, on your computer and in your own backups:
# ca.key signs the certificates, so whoever has it can let a device in. A lost device is
# shut out by making a new CA in a new DIR, copying its client-ca.pem to the server and
# giving each device you keep a new certificate.
#
# openssl asks for the passphrase of ca.key and for a password for each .p12, which the
# device asks for as it installs it. SPORTSTOOLS_CA_PASSPHRASE and SPORTSTOOLS_P12_PASSWORD
# answer for a run that has no one to type them, such as CI's.
set -eu

# Git Bash would take a subject such as "/CN=..." for a path and rewrite it. Elsewhere this
# setting means nothing.
export MSYS2_ARG_CONV_EXCL="/CN="

usage() {
    echo "usage: $0 ca DIR | $0 device DIR NAME" >&2
    exit 2
}

# How long each lasts, in days: the CA ten years, a device's certificate about two.
CA_DAYS=3650
DEVICE_DAYS=825

ca() {
    dir=$1
    if [ -e "$dir/ca.key" ]; then
        echo "error: $dir already has a CA. Give a new DIR to make another." >&2
        exit 1
    fi
    mkdir -p "$dir"
    umask 077
    # The passphrase encrypts ca.key, so a copy of the file alone lets no device in.
    # A run that fails leaves nothing, so it can be run again.
    # shellcheck disable=SC2086
    openssl req -x509 -newkey rsa:3072 -days "$CA_DAYS" \
        -subj "/CN=SportsTools client CA" \
        -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        ${SPORTSTOOLS_CA_PASSPHRASE:+-passout env:SPORTSTOOLS_CA_PASSPHRASE} \
        -keyout "$dir/ca.key" -out "$dir/client-ca.pem" ||
        { rm -f "$dir/ca.key" "$dir/client-ca.pem"; exit 1; }
    chmod 644 "$dir/client-ca.pem"
    echo "Made the CA in $dir. Copy $dir/client-ca.pem to deploy/caddy/ on the server."
}

device() {
    dir=$1
    name=$2
    case $name in
        *[!A-Za-z0-9_-]* | "") echo "error: name the device with letters, digits, - and _." >&2; exit 2 ;;
    esac
    if [ ! -e "$dir/ca.key" ]; then
        echo "error: $dir has no CA. Make one first: $0 ca $dir" >&2
        exit 1
    fi
    if [ -e "$dir/$name.p12" ]; then
        echo "error: $dir/$name.p12 already exists. Give the device another name." >&2
        exit 1
    fi
    umask 077
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    # A certificate for signing in as a client, and nothing else.
    printf '%s\n' \
        "basicConstraints=critical,CA:FALSE" \
        "keyUsage=critical,digitalSignature,keyEncipherment" \
        "extendedKeyUsage=clientAuth" >"$work/extensions"
    openssl req -new -newkey rsa:2048 -noenc -subj "/CN=SportsTools $name" \
        -keyout "$work/key.pem" -out "$work/request.pem"
    # shellcheck disable=SC2086
    openssl x509 -req -in "$work/request.pem" -days "$DEVICE_DAYS" \
        -CA "$dir/client-ca.pem" -CAkey "$dir/ca.key" \
        ${SPORTSTOOLS_CA_PASSPHRASE:+-passin env:SPORTSTOOLS_CA_PASSPHRASE} \
        -set_serial "0x$(openssl rand -hex 16)" -extfile "$work/extensions" \
        -out "$work/cert.pem"
    # SHA-1 and triple DES, which every phone's certificate store reads; the newer
    # defaults are refused by some, with a message that the password is wrong.
    # shellcheck disable=SC2086
    openssl pkcs12 -export -name "SportsTools $name" \
        -inkey "$work/key.pem" -in "$work/cert.pem" \
        -certpbe PBE-SHA1-3DES -keypbe PBE-SHA1-3DES -macalg sha1 \
        ${SPORTSTOOLS_P12_PASSWORD:+-passout env:SPORTSTOOLS_P12_PASSWORD} \
        -out "$work/device.p12"
    # Only now, so a run that fails leaves nothing behind. The certificate stays beside the
    # CA, to see when it runs out; its key is only in the .p12.
    cp "$work/cert.pem" "$dir/$name.pem"
    cp "$work/device.p12" "$dir/$name.p12"
    echo "Made $dir/$name.p12, valid for $DEVICE_DAYS days. Install it on the device, then"
    echo "delete it there and here: the device keeps its own copy."
}

[ $# -ge 2 ] || usage
case $1 in
    ca) [ $# -eq 2 ] || usage; ca "$2" ;;
    device) [ $# -eq 3 ] || usage; device "$2" "$3" ;;
    *) usage ;;
esac
