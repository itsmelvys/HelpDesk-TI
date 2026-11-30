# Mostra, para o video: 401 sem token e 404 ao tentar ver o chamado de outra pessoa.
$base = "http://localhost:8000"

function Chamar($titulo, $metodo, $rota, $token) {
    $cab = @{}
    if ($token) { $cab.Authorization = "Bearer $token" }
    try { $status = (Invoke-WebRequest -UseBasicParsing -Method $metodo -Uri "$base$rota" -Headers $cab).StatusCode }
    catch { if (-not $_.Exception.Response) { throw }; $status = [int]$_.Exception.Response.StatusCode }
    $cor = if ($status -lt 300) { "Green" } else { "Yellow" }
    Write-Host ("{0,-46} {1,-5} {2,-16} -> {3}" -f $titulo, $metodo, $rota, $status) -ForegroundColor $cor
}

function Entrar($nome) {
    $corpo = @{ email = "$nome@empresa.com"; senha = "Helpdesk2026" } | ConvertTo-Json
    (Invoke-RestMethod -Method Post -Uri "$base/auth/login" -ContentType "application/json" -Body $corpo).access_token
}

$ana = Entrar "ana"
$bruno = Entrar "bruno"
Chamar "1. Sem token"                          "GET" "/chamados"
Chamar "2. Token falso"                        "GET" "/chamados"   "token.falso.aqui"
Chamar "3. Ana ve o proprio chamado"           "GET" "/chamados/1" $ana
Chamar "4. Bruno tenta ver o chamado da Ana"   "GET" "/chamados/1" $bruno
