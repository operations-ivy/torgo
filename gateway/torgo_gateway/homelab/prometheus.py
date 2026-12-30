"""Prometheus: hosts, services and alerts, from a fixed set of queries."""

from collections import defaultdict
from dataclasses import dataclass, field

import httpx

from . import names
from .wording import ago, duration

# node-exporter's targets: the cluster's DaemonSet, and one job per other host.
_HOST_JOBS = 'job=~"node-exporter|.+-node"'

# One value a host; %s is _HOST_JOBS.
_HOST_QUERIES = {
    "cpu": '100 * (1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle",%s}[5m])))',
    "memory": "100 * (1 - node_memory_MemAvailable_bytes{%s} / node_memory_MemTotal_bytes)",
    "disk": '100 * (1 - node_filesystem_avail_bytes{mountpoint="/",%s} / node_filesystem_size_bytes)',
    "temperature": "max by (instance) (node_thermal_zone_temp{%s})",
    "uptime": "time() - node_boot_time_seconds{%s}",
}

# (kind, its label, wanted, ready)
_WORKLOADS = (
    ("Deployment", "deployment", "kube_deployment_spec_replicas", "kube_deployment_status_replicas_available"),
    ("StatefulSet", "statefulset", "kube_statefulset_replicas", "kube_statefulset_status_replicas_ready"),
    (
        "DaemonSet",
        "daemonset",
        "kube_daemonset_status_desired_number_scheduled",
        "kube_daemonset_status_number_ready",
    ),
)


class Unavailable(RuntimeError):
    """Prometheus or Loki didn't answer."""


@dataclass(frozen=True)
class Sample:
    labels: dict[str, str]
    value: float


@dataclass
class Host:
    name: str
    instance: str
    up: bool
    readings: dict[str, float] = field(default_factory=dict)

    def __str__(self) -> str:
        if not self.up:
            return f"{self.name}: DOWN (its metrics can't be read)"
        shown = [
            f"{label} {self.readings[key]:.0f}{unit}"
            for key, label, unit in (
                ("cpu", "CPU", "%"),
                ("memory", "memory", "% used"),
                ("disk", "root disk", "% full"),
                ("temperature", "temperature", " °C"),
            )
            if key in self.readings
        ]
        if "uptime" in self.readings:
            shown.append(f"up {duration(self.readings['uptime'])}")
        return f"{self.name}: {', '.join(shown) or 'up, no readings'}"


@dataclass(frozen=True)
class Workload:
    namespace: str
    name: str
    kind: str
    wanted: int
    ready: int

    @property
    def healthy(self) -> bool:
        return self.ready >= self.wanted

    def __str__(self) -> str:
        if self.wanted == 0:
            state = "scaled to zero"
        else:
            state = f"{self.ready} of {self.wanted} ready" + ("" if self.healthy else " (NOT HEALTHY)")
        return f"{self.namespace}/{self.name} ({self.kind}): {state}"


class Prometheus:
    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def query(self, promql: str) -> list[Sample]:
        try:
            response = self._client.get("/api/v1/query", params={"query": promql})
            response.raise_for_status()
            results = response.json()["data"]["result"]
        except (httpx.HTTPError, ValueError) as error:
            raise Unavailable(f"Prometheus didn't answer: {error}") from error
        return [Sample(result["metric"], float(result["value"][1])) for result in results]

    # Hosts

    def hosts(self) -> list[Host]:
        nodenames = {
            sample.labels["instance"]: sample.labels["nodename"]
            for sample in self.query(f"node_uname_info{{{_HOST_JOBS}}}")
        }
        hosts: dict[str, Host] = {}
        for sample in self.query(f"up{{{_HOST_JOBS}}}"):
            instance = sample.labels["instance"]
            # A host that's down has no uname: its target's label names it.
            label = nodenames.get(instance) or sample.labels.get("node", instance)
            hosts[instance] = Host(names.host(label) or label, instance, up=sample.value == 1)
        for reading, promql in _HOST_QUERIES.items():
            for sample in self.query(promql % _HOST_JOBS):
                if found := hosts.get(sample.labels["instance"]):
                    found.readings[reading] = sample.value
        return sorted(hosts.values(), key=lambda one: one.name)

    def disks(self, instance: str) -> list[str]:
        """Each real filesystem of a host, by where it's mounted."""
        match = f'instance="{instance}",fstype=~"ext4|xfs|btrfs"'
        used = self.query(
            f"100 * (1 - node_filesystem_avail_bytes{{{match}}} / node_filesystem_size_bytes{{{match}}})"
        )
        return [f"{sample.labels['mountpoint']} {sample.value:.0f}% full" for sample in used]

    def pods_on(self, node: str) -> list[str]:
        running = self.query(
            f'kube_pod_info{{node="{node}"}} * on (namespace, pod) group_left () '
            '(kube_pod_status_phase{phase="Running"} == 1)'
        )
        return sorted(f"{sample.labels['namespace']}/{sample.labels['pod']}" for sample in running)

    # Services

    def workloads(self) -> list[Workload]:
        found = []
        for kind, label, wanted_metric, ready_metric in _WORKLOADS:
            ready = {
                (sample.labels["namespace"], sample.labels[label]): int(sample.value)
                for sample in self.query(ready_metric)
            }
            for sample in self.query(wanted_metric):
                key = (sample.labels["namespace"], sample.labels[label])
                found.append(Workload(*key, kind, wanted=int(sample.value), ready=ready.get(key, 0)))
        return sorted(found, key=lambda one: (one.namespace, one.name))

    def apps(self) -> dict[str, str]:
        """Argo CD's apps: "Synced, Healthy" by name."""
        return {
            sample.labels["name"]: f"{sample.labels['sync_status']}, {sample.labels['health_status']}"
            for sample in self.query("argocd_app_info")
        }

    def cronjobs(self) -> dict[tuple[str, str], str]:
        """When each CronJob last succeeded, by namespace and name."""
        succeeded = self.query("time() - kube_cronjob_status_last_successful_time")
        return {
            (sample.labels["namespace"], sample.labels["cronjob"]): f"last succeeded {ago(sample.value)}"
            for sample in succeeded
        }

    def restarts(self) -> dict[tuple[str, str], int]:
        """Pods that restarted in the last day, and how often."""
        counts: dict[tuple[str, str], int] = defaultdict(int)
        for sample in self.query("round(increase(kube_pod_container_status_restarts_total[1d])) > 0"):
            counts[sample.labels["namespace"], sample.labels["pod"]] += int(sample.value)
        return dict(counts)

    def silent_targets(self) -> list[str]:
        """What Prometheus should be reading, and can't."""
        return sorted(
            {f"{sample.labels['job']} on {sample.labels['instance']}" for sample in self.query("up == 0")}
        )

    # Alerts

    def alerts(self) -> list[str]:
        """The firing alerts; Watchdog always fires, to prove that alerting works."""
        firing = self.query('ALERTS{alertstate="firing",alertname!="Watchdog"}')
        hidden = {"__name__", "alertname", "alertstate", "severity", "prometheus", "endpoint", "uid"}
        lines = []
        for sample in firing:
            about = ", ".join(f"{key}={value}" for key, value in sample.labels.items() if key not in hidden)
            lines.append(f"{sample.labels['alertname']} ({sample.labels.get('severity', 'none')}): {about}")
        return sorted(lines)
