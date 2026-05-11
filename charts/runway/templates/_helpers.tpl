{{/*
Expand the name of the chart.
*/}}
{{- define "runway.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
Create a default fully qualified app name.
*/}}
{{- define "runway.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $name := default .Chart.Name .Values.nameOverride -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "runway.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
Common labels.
*/}}
{{- define "runway.labels" -}}
helm.sh/chart: {{ include "runway.chart" . }}
{{ include "runway.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/*
Selector labels.
*/}}
{{- define "runway.selectorLabels" -}}
app.kubernetes.io/name: {{ include "runway.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "runway.service.fullname" -}}
{{- printf "%s-service" (include "runway.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "runway.pythonWorker.fullname" -}}
{{- printf "%s-python-worker" (include "runway.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "runway.natsServiceName" -}}
{{- default (printf "%s-nats" .Release.Name) .Values.nats.serviceName | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "runway.natsUrl" -}}
{{- if .Values.nats.enabled -}}
{{- printf "nats://%s:%v" (include "runway.natsServiceName" .) (default 4222 .Values.nats.servicePort) -}}
{{- else -}}
{{- required "nats.external.url is required when nats.enabled=false" .Values.nats.external.url -}}
{{- end -}}
{{- end -}}

{{- define "runway.service.image" -}}
{{- printf "%s:%s" .Values.service.image.repository (default .Chart.AppVersion .Values.service.image.tag) -}}
{{- end -}}

{{- define "runway.pythonWorker.image" -}}
{{- printf "%s:%s" .Values.workers.python.image.repository (default .Chart.AppVersion .Values.workers.python.image.tag) -}}
{{- end -}}

{{- define "runway.startupWait.image" -}}
{{- printf "%s:%s" .Values.startup.waitImage.repository .Values.startup.waitImage.tag -}}
{{- end -}}
