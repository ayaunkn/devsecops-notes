{{/* Contexte de sécurité commun aux conteneurs : conforme Pod Security Standards "restricted" */}}
{{- define "notes.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
runAsNonRoot: true
capabilities:
  drop: ["ALL"]
seccompProfile:
  type: RuntimeDefault
{{- end }}
