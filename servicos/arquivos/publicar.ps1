# Publica (ou atualiza) o serviço de arquivos no Cloud Run.
# Uso, na pasta do projeto:  powershell -ExecutionPolicy Bypass -File servicos\arquivos\publicar.ps1
#
# - Build: conta própria "build-servicos", só com roles/cloudbuild.builds.builder. A conta padrão do Compute
#   não tem permissão nenhuma (política da organização), e por isso o build com ela falha.
# - Execução: o serviço roda como storage-anexos (acesso só ao bucket de anexos, assina URLs sem chave).
# - Acesso: a URL é pública na internet, mas toda rota exige o token do segredo arquivos-servico-token
#   (--no-invoker-iam-check: o back-end não tem identidade Google para o IAM do Cloud Run).
$g  = "$env:LOCALAPPDATA\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"
$P  = "projeto-homolog"
$SA = "storage-anexos@$P.iam.gserviceaccount.com"
$BUILD = "build-servicos@$P.iam.gserviceaccount.com"
$fonte = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "1/3 conta de build..."
& $g iam service-accounts describe $BUILD --project $P --format="value(email)" 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    & $g iam service-accounts create build-servicos --display-name="Build dos servicos (Cloud Build)" --project $P
    if ($LASTEXITCODE -ne 0) { Write-Host "ERRO ao criar a conta de build"; exit 1 }
    Start-Sleep -Seconds 20   # propagação da conta nova
}
& $g projects add-iam-policy-binding $P --member="serviceAccount:$BUILD" --role=roles/cloudbuild.builds.builder --condition=None --format="value(etag)" | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "ERRO ao dar permissão de build"; exit 1 }

Write-Host "2/3 publicando (3 a 5 minutos)..."
& $g run deploy gabinete-arquivos --source $fonte --region southamerica-east1 --project $P `
    --build-service-account "projects/$P/serviceAccounts/$BUILD" `
    --service-account $SA --no-invoker-iam-check `
    --set-env-vars "BUCKET=projeto-homolog-anexos,SA_EMAIL=$SA" `
    --set-secrets "TOKEN=arquivos-servico-token:latest" `
    --min-instances 0 --max-instances 3 --memory 512Mi --cpu 1 --concurrency 40 --timeout 30 --quiet
if ($LASTEXITCODE -ne 0) { Write-Host "ERRO na publicação - copie as mensagens acima e envie"; exit 1 }

Write-Host "3/3 endereço do serviço:"
& $g run services describe gabinete-arquivos --region southamerica-east1 --project $P --format="value(status.url)"
