# OpenBao on Umapyoi

Argo CD deploys three Raft servers in the `openbao` namespace. Each needs a distinct
Kubernetes node and a 10 GiB `ceph-rbd` claim. Two unsealed voters form a quorum.
The chart uses HTTP for the in-cluster API. Configure TLS before sending production
secrets over the network.

## First deployment

Follow the [OpenBao Raft bootstrap procedure](https://openbao.org/docs/platform/k8s/helm/examples/ha-with-raft/)
only for a new cluster with empty volumes. An existing standalone installation
requires a separate storage migration.

1. Check that all three claims are bound and the pods are running. Sealed pods
   stay unready.
2. Run `bao operator init` inside **only `openbao-0`** from a private terminal.
   Secure the unseal shares and initial root token outside the cluster. Keep
   them out of Git, logs and command arguments.
3. Run `kubectl -n openbao exec -it openbao-0 -- bao operator unseal` once for
   each required share, entering it at the prompt.
4. On each of `openbao-1` and `openbao-2`, run
   `bao operator raft join http://openbao-0.openbao-internal:8200` inside the pod,
   then unseal that pod using shares from step 2.
5. Verify all three pods are Ready. From an authenticated session, check that
   `bao operator raft list-peers` shows one leader and two followers, all voters.

## Restarts

Restart one server at a time. A pod that retains its volume only needs to be
unsealed. Wait for it to rejoin as a healthy voter before restarting another.
