#!/bin/bash
# Upload one local file to EOS /eos/vbc/group via WebDAV and verify it.
# usage: upload_webdav.sh <local file> <EOS path, /eos/vbc/group/...>
#
# xrdcp/xrdfs map the proxy to gid 43000, which has no quota in /eos/vbc/group (writes fail with 3021).
# WebDAV with the same proxy maps to ang.li:cms, so writes are allowed. One of the two MGMs at a time has sent
# writes to a broken redirect ("https://root//..."): mgm-1 on 2026-11-16, mgm-2 on 2026-11-23. So every try
# uses the eos.grid alias first and falls back to mgm-2 directly.
# Size and adler32 of the EOS copy are compared to the local file via xrdfs (reads work with gid 43000).

local_file=$1
eos_path=$2
WEBDAV_URLS=${WEBDAV_URLS:-"https://eos.grid.vbc.ac.at:8443 https://mgm-2.eos.grid.vbc.ac.at:8443"}
XROOTD_URL=root://eos.grid.vbc.ac.at
CA_DIR=/etc/grid-security/certificates
N_TRIES=3

if [ ! -f "$local_file" ] || [ -z "$eos_path" ]; then
  echo "upload_webdav.sh: usage: upload_webdav.sh <local file> <EOS path>" >&2
  exit 2
fi

webdav_curl() {
  curl -sS --max-time 3600 --cert "$X509_USER_PROXY" --key "$X509_USER_PROXY" --capath "$CA_DIR" "$@"
}

local_size=$(stat -c %s "$local_file")
local_adler=$(xrdadler32 "$local_file" | awk '{print $1}')
eos_dir=$(dirname "$eos_path")

for try in $(seq 1 $N_TRIES); do
  for WEBDAV_URL in $WEBDAV_URLS; do
    # WebDAV PUT does not create parent directories, so MKCOL the directory first
    if ! xrdfs "$XROOTD_URL" stat -q IsDir "$eos_dir" >/dev/null 2>&1; then
      webdav_curl -X MKCOL "$WEBDAV_URL$eos_dir/" -o /dev/null
    fi
    if webdav_curl --fail -L --location-trusted -T "$local_file" "$WEBDAV_URL$eos_path" -o /dev/null; then
      eos_size=$(xrdfs "$XROOTD_URL" stat "$eos_path" 2>/dev/null | awk '/^Size:/{print $2}')
      eos_adler=$(xrdfs "$XROOTD_URL" query checksum "$eos_path" 2>/dev/null | awk '{print $2}')
      if [ "$eos_size" == "$local_size" ] && [ "$eos_adler" == "$local_adler" ]; then
        echo "upload_webdav.sh: OK $eos_path via $WEBDAV_URL size $local_size adler32 $local_adler"
        exit 0
      fi
      echo "upload_webdav.sh: try $try: mismatch for $eos_path via $WEBDAV_URL: size $eos_size vs $local_size, adler32 $eos_adler vs $local_adler" >&2
    else
      echo "upload_webdav.sh: try $try: PUT failed for $eos_path via $WEBDAV_URL" >&2
    fi
  done
  sleep 60
done
echo "upload_webdav.sh: FAILED $eos_path" >&2
exit 1
