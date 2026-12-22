#!/command/with-contenv sh
# with-contenv: the base image starts this without the container environment, and
# the voice scripts need SUPERVISOR_TOKEN.
set -e
exec python3 -u /app/main.py --options /data/options.json --data /data
