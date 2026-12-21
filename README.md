# Monitoring Kubernetes clusters using Prometheus and Grafana

Plain Kubernetes manifests (no operator, no Helm) that deploy a single-replica
monitoring stack into the `monitoring` namespace with one command.

## Features

* Prometheus v3 with Kubernetes service discovery (nodes, pods, EndpointSlices)
* Container metrics from the kubelet's built-in cAdvisor (`/metrics/cadvisor`,
  scraped through the API server proxy; no separate cAdvisor needed)
* kube-state-metrics v2 and node-exporter v1
* Alertmanager with e-mail notifications
* Preconfigured alert rules and the recording rules the dashboards need
* Grafana with the Prometheus datasource and the dashboards from
  `GrafanaMonitoringDashboard/` provisioned automatically
* Opt-in scraping of any pod or service annotated with `prometheus.io/scrape: "true"`
* RBAC, resource requests/limits, probes, non-root and read-only containers

This is **not** highly available: every component runs one replica.

| Component          | Image                                                          |
|--------------------|----------------------------------------------------------------|
| Prometheus         | `quay.io/prometheus/prometheus:v3.17.0`                        |
| Alertmanager       | `quay.io/prometheus/alertmanager:v0.35.1`                      |
| Grafana            | `docker.io/grafana/grafana:13.4.0`                             |
| kube-state-metrics | `registry.k8s.io/kube-state-metrics/kube-state-metrics:v2.21.0` |
| node-exporter      | `quay.io/prometheus/node-exporter:v1.13.1`                     |

## Prerequisites

* Kubernetes 1.29 or newer (manifests are validated against 1.35 in CI) and
  `kubectl` 1.27+ (for `kubectl apply -k` with the `labels` field)
* A default StorageClass for the three PersistentVolumeClaims
  (Prometheus 20Gi, Grafana 2Gi, Alertmanager 1Gi). Without one, replace each
  `persistentVolumeClaim` volume with `emptyDir: {}` as noted in the manifests.
* node-exporter uses `hostNetwork`, `hostPID` and host port 9100, so the
  `monitoring` namespace is labelled `pod-security.kubernetes.io/enforce: privileged`.
* Optional: an SMTP account for alert e-mails

## Deploy

```shell
# 1. Namespace and secrets (never commit real credentials)
kubectl apply -f namespace.yaml
kubectl -n monitoring create secret generic grafana-credentials \
  --from-literal=admin-user=admin \
  --from-literal=admin-password="$(openssl rand -base64 24)"
# optional, for alert e-mails:
kubectl -n monitoring create secret generic alertmanager-smtp \
  --from-literal=password='<smtp-password>'

# 2. Everything else
kubectl apply --server-side -k .
```

`--server-side` is recommended because the dashboard ConfigMaps are large and
client-side apply stores a copy of each object in an annotation limited to 256 KiB.

Templates for both secrets are in `grafana/grafana-credentials-secret.example.yaml`
and `alertmanager/alertmanager-smtp-secret.example.yaml`.

## Access

```shell
kubectl -n monitoring port-forward svc/grafana 3000:3000        # http://localhost:3000
kubectl -n monitoring port-forward svc/prometheus 9090:9090     # http://localhost:9090
kubectl -n monitoring port-forward svc/alertmanager 9093:9093   # http://localhost:9093
```

Log in to Grafana with the credentials from the `grafana-credentials` Secret.
For permanent access, put an Ingress or LoadBalancer in front of the services.

## Configuration

* **Alert rules:** `prometheus/prometheus-configmap.yaml`, key `alerting.rules.yml`.
* **Recording rules:** same file, key `recording.rules.yml`. These follow the
  kubernetes-mixin / node-mixin names that the dashboards query.
* **Scrape jobs:** same file, key `prometheus.yml`.
* **Alert e-mails:** edit `alertmanager/alertmanager-configmap.yaml` (recipient,
  sender, `smarthost`, `auth_username`). The password is read from the
  `alertmanager-smtp` Secret.
* **Grafana e-mail (optional):** add `GF_SMTP_ENABLED`, `GF_SMTP_HOST`,
  `GF_SMTP_USER`, `GF_SMTP_PASSWORD` (from a Secret) to the Grafana Deployment.
* **kube-state-metrics labels:** v2 no longer exports Kubernetes labels as
  `kube_*_labels` by default. Add `--metric-labels-allowlist=...` to the
  container args if you need them.

After editing a ConfigMap, run `kubectl apply --server-side -k .` again.
Prometheus picks up changes after the kubelet syncs the ConfigMap; to reload at
once, port-forward and run `curl -X POST http://localhost:9090/-/reload`.

## Control-plane metrics

The `kube-scheduler`, `kube-controller-manager`, `kube-proxy` and `coredns`
jobs only work where those components are reachable from inside the cluster.
On kubeadm clusters the scheduler and controller-manager listen on 127.0.0.1 by
default (set `--bind-address=0.0.0.0`), and kube-proxy's metrics listen on
127.0.0.1:10249 (set `metricsBindAddress: 0.0.0.0:10249`). Managed clusters
(EKS, GKE, AKS) usually do not expose them, and the related dashboards stay empty.

## Upgrading

Image versions are pinned in the manifests. To upgrade, change the tag, read the
component's release notes for removed flags or renamed metrics, run the checks
below, then `kubectl apply --server-side -k .`.

## Validating locally

The same checks run in CI (`.github/workflows/ci.yml`):

```shell
yamllint --strict .
kubectl kustomize . > rendered.yaml
kubeconform -strict -summary -kubernetes-version 1.35.0 rendered.yaml
python hack/extract_configmap.py prometheus/prometheus-configmap.yaml out/prometheus
promtool check config --syntax-only out/prometheus/prometheus.yml
promtool check rules out/prometheus/alerting.rules.yml out/prometheus/recording.rules.yml
python hack/extract_configmap.py alertmanager/alertmanager-configmap.yaml out/alertmanager
amtool check-config out/alertmanager/alertmanager.yml
python hack/dashboard_metrics.py --check hack/known-metrics.txt
```

`hack/dashboard_metrics.py` lists every metric name used in the dashboards'
PromQL. `hack/known-metrics.txt` is the allow-list it checks against: each name
was confirmed against the live `/metrics` output of the component versions
used here, the recording rules, or (kubelet only) the Kubernetes v1.35 metrics
reference. When a dashboard starts using a new metric, confirm the name and add
it there.

## Troubleshooting

* **Pods stuck in Pending:** no default StorageClass. Create one or switch the
  volumes to `emptyDir`.
* **Grafana pod in CreateContainerConfigError:** the `grafana-credentials`
  Secret is missing.
* **Targets down in Prometheus (Status → Targets):** for `kubelet` check the
  `nodes/proxy` RBAC; for control-plane jobs see the section above; for
  node-exporter make sure host port 9100 is free on every node.
* **Empty dashboard panels:** check that the `kube-state-metrics`, `kubelet` and
  `node-exporter` targets are up and that the recording rules exist
  (Status → Rules).

## Dashboards

The JSON files in `GrafanaMonitoringDashboard/` are provisioned into the
**Kubernetes** folder in Grafana. You can also import them by hand
(Dashboards → New → Import). They use the datasource named `prometheus`
(uid `prometheus`) or a `$datasource` variable. Grafana migrates the older
dashboard schema and the legacy `graph` panels when it loads them.

The VerneMQ dashboard expects VerneMQ 2.x metric names (`vernemq_` prefix,
checked against VerneMQ 2.2.1). Add a scrape job, or the `prometheus.io/scrape`
annotation, for your VerneMQ pods on port 8888.

### Restored dashboards

The dashboards that used to live in `grafana/grafana-dashboards-configmap.yaml`
are back, ported to node-exporter 1.x, kube-state-metrics v2 and kubelet
cAdvisor metric names (ConfigMap `grafana-dashboards-restored`).

| Dashboard | What it shows | Scrape jobs |
|---|---|---|
| Kubernetes / Capacity Planning | Cluster CPU idle, load, memory, disk I/O, network, pod slots | node-exporter, kube-state-metrics |
| Kubernetes / Cluster Health | Control plane down, firing/pending alerts, crashlooping pods, node conditions | apiserver, kube-scheduler, kube-controller-manager, kube-state-metrics |
| Kubernetes / Deployments | One Deployment: CPU, memory, network, replicas, generations | kube-state-metrics, kubelet (cAdvisor) |
| Kubernetes / All Nodes | Cluster-wide node CPU, load, memory, disk and network | node-exporter |
| Kubernetes / Cluster (All) | Capacity vs requests, deployments, nodes, pods, containers, jobs | kube-state-metrics, node-exporter |
| Kubernetes / Pod and Cluster Monitoring | Cluster memory/CPU/filesystem gauges, per-container CPU, memory, network | node-exporter, kubelet (cAdvisor) |
| Kubernetes / Resource Requests | CPU and memory requests/limits against allocatable | kube-state-metrics |
| Kubernetes / Pods | One pod: memory vs requests/limits, CPU, network | kubelet (cAdvisor), kube-state-metrics |

Nine old dashboards were not brought back because a newer version of the same
dashboard is already here: `k8s-resources-cluster`, `k8s-resources-namespace`,
`k8s-resources-pod`, `nodes` and `statefulset` (same dashboard uid as the
current files), `k8s-cluster-rsrc-use` / `k8s-node-rsrc-use` (now *USE Method /
Cluster* and *USE Method / Node*), `kubelet` (now *Kubernetes / Kubelet*) and
`kube-dns` (kube-dns/dnsmasq metrics; replaced by *CoreDNS*).

### Health dashboards

ConfigMap `grafana-dashboards-health`:

| Dashboard | What it shows | Scrape jobs |
|---|---|---|
| Alertmanager / Overview | Active/suppressed alerts, silences, notifications and failures per integration, latency, Prometheus notification queue | alertmanager, prometheus |
| Prometheus / TSDB & Scrape Health | Targets up/down per job, scrape duration, samples and churn per job, head series, TSDB failures, rule evaluation time | prometheus (plus every job for `up`/`scrape_*`) |
| Grafana / Self-Monitoring | HTTP rate/latency per status and handler, API responses, DB pool, object counts, memory | grafana |
| Kubernetes / Workloads Health | Deployments/DaemonSets/StatefulSets replica mismatch, Jobs, CronJobs | kube-state-metrics |
| Kubernetes / Pod & Container Health | Pending/failed/not-ready pods, CrashLoopBackOff, image pull errors, restarts, OOMKilled, CPU throttling, memory vs limit | kube-state-metrics, kubelet (cAdvisor) |
| Kubernetes / Capacity: Requests vs Limits vs Allocatable | Requests, limits and real usage vs allocatable, per node and namespace, ResourceQuota usage | kube-state-metrics, kubelet (cAdvisor) |
| Node Exporter / Node Detail | One node: CPU modes, load, memory, swap, disk throughput/IOPS/busy, filesystems and inodes, network errors, conntrack, PSI | node-exporter |

Panels about restarts, OOMKilled, CrashLoopBackOff, unschedulable pods or
CronJob last run stay empty until that state happens: kube-state-metrics only
exports those series when it exists.

![Total and used cluster resources](https://raw.githubusercontent.com/hadieht/kubernetes-monitoring-prometheus-grafana/main/screenshots/total.png)
![Pods usage](https://raw.githubusercontent.com/hadieht/kubernetes-monitoring-prometheus-grafana/main/screenshots/pods.png)
![Containers usage](https://raw.githubusercontent.com/hadieht/kubernetes-monitoring-prometheus-grafana/main/screenshots/containers.png)
![systemd usage](https://raw.githubusercontent.com/hadieht/kubernetes-monitoring-prometheus-grafana/main/screenshots/systemd.png)
![Filtering metrics by nodes](https://raw.githubusercontent.com/hadieht/kubernetes-monitoring-prometheus-grafana/main/screenshots/by_nodes.png)
