#!/usr/bin/bash

# Shared, read-only model store on node-local disk, when the node has one.
# APPTAINER_CACHEDIR is deliberately not set here: the obvious values are either
# NFS ($HOME, 1 GbE, multi-minute first pulls) or a world-writable parent that
# another user can pre-create as a symlink. Per-user cache provisioning is left
# to the admin; apptainer's own default is $HOME/.apptainer until then.
if [ -d /var/lib/llm ]; then
    export NERV_MODEL_DIR="${NERV_MODEL_DIR:-/var/lib/llm}"
fi
