GPU_GROUPS = {"ACMLANAdmins", "ACMComputeUsers"}
GPU_IMAGE = "quay.io/jupyter/pytorch-notebook:cuda12-2026-12-14"

CPU_PROFILE = {
    "display_name": "CPU",
    "description": "Standard server, no GPU.",
    "slug": "cpu",
    "default": True,
}

GPU_PROFILE = {
    "display_name": "GPU",
    "description": "One GPU share. Please stop your server when done.",
    "slug": "gpu",
    "kubespawner_override": {
        "image": GPU_IMAGE,
        "extra_resource_limits": {"nvidia.com/gpu": "1"},
        "extra_pod_config": {"runtimeClassName": "nvidia"},
        "node_selector": {"nvidia.com/gpu.present": "true"},
        "cpu_limit": 8,
        "mem_limit": "16G",
        "image_pull_policy": "IfNotPresent",
    },
}


def profiles(spawner):
    groups = {g.name for g in spawner.user.groups}
    if groups & GPU_GROUPS:
        return [CPU_PROFILE, GPU_PROFILE]
    return [CPU_PROFILE]


c.KubeSpawner.profile_list = profiles