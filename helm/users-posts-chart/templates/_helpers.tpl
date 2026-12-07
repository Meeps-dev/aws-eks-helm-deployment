{{- define "users-posts-chart.deploymentName" -}}
{{- required "names.deployment is required" .Values.names.deployment -}}
{{- end -}}

{{- define "users-posts-chart.serviceName" -}}
{{- required "names.service is required" .Values.names.service -}}
{{- end -}}

{{- define "users-posts-chart.configMapName" -}}
{{- if eq .Values.names.configMap .Values.names.schemaConfigMap -}}
{{- fail "names.configMap and names.schemaConfigMap must be different" -}}
{{- end -}}
{{- if .Values.migration.enabled -}}
{{- required "names.schemaConfigMap is required during migration" .Values.names.schemaConfigMap -}}
{{- else -}}
{{- required "names.configMap is required" .Values.names.configMap -}}
{{- end -}}
{{- end -}}

{{- define "users-posts-chart.pdbName" -}}
{{- required "names.pdb is required" .Values.names.pdb -}}
{{- end -}}

{{- define "users-posts-chart.ingressName" -}}
{{- required "names.ingress is required" .Values.names.ingress -}}
{{- end -}}

{{- define "users-posts-chart.hpaName" -}}
{{- required "names.hpa is required" .Values.names.hpa -}}
{{- end -}}

{{- define "users-posts-chart.networkPolicyName" -}}
{{- required "names.networkPolicy is required" .Values.names.networkPolicy -}}
{{- end -}}

{{- define "users-posts-chart.migrationJobName" -}}
{{- required "names.migrationJob is required" .Values.names.migrationJob -}}
{{- end -}}

{{- define "users-posts-chart.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "users-posts-chart.apiSelectorLabels" -}}
{{ include "users-posts-chart.selectorLabels" . }}
app.kubernetes.io/component: api
{{- end -}}

{{- define "users-posts-chart.labels" -}}
{{ include "users-posts-chart.selectorLabels" . }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: meeps-platform
environment: {{ .Values.environment | quote }}
{{- end -}}

{{- define "users-posts-chart.image" -}}
{{- $repository := required "image.repository is required" .Values.image.repository -}}
{{- $digest := required "image.digest is required" .Values.image.digest -}}
{{- if not (regexMatch "^sha256:[a-f0-9]{64}$" $digest) -}}
{{- fail "image.digest must be a valid SHA-256 digest" -}}
{{- end -}}
{{- printf "%s@%s" $repository $digest -}}
{{- end -}}

{{- define "users-posts-chart.containerConfig" -}}
envFrom:
  - configMapRef:
      name: {{ include "users-posts-chart.configMapName" . }}
volumeMounts:
  - name: application-secrets
    mountPath: {{ .Values.secrets.mountPath | quote }}
    readOnly: true
  - name: rds-ca
    mountPath: /mnt/rds-ca
    readOnly: true
  - name: temporary
    mountPath: /tmp
{{- end -}}

{{- define "users-posts-chart.volumes" -}}
- name: application-secrets
  csi:
    driver: secrets-store.csi.k8s.io
    readOnly: true
    volumeAttributes:
      secretProviderClass: {{ .Values.secrets.providerClassName | quote }}
- name: rds-ca
  configMap:
    name: meeps-rds-ca
- name: temporary
  emptyDir: {}
{{- end -}}
