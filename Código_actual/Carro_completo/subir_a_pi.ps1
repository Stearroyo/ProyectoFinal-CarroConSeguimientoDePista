# Sube a la Raspberry Pi el codigo del carro (conductor, maniobra de la V, programa de la Pi).
#   powershell -ExecutionPolicy Bypass -File .\subir_a_pi.ps1
# 1) respalda en la Pi los archivos que cambian (*_antes_<fecha y hora>.py)
# 2) copia los nuevos, los compila y compara md5 con los de la laptop
# No toca el ESP32 (los ajustes como rl=100 ya estan puestos).
# Despues: cerrar y volver a abrir interfaz_carro.py para que cargue el codigo nuevo.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$archivos = @("conductor_predictivo.py", "bifurcacion_decidida.py", "pi_conducir.py", "config_carro.py",
              "pi_hardware.py", "comun.py", "config_colores.py", "sim_realista.py")

$pi = $null
foreach ($h in @("raspberry8.local", "192.168.50.222", "172.20.10.2")) {
    ssh -o BatchMode=yes -o ConnectTimeout=6 "raspberry8@$h" "true" 2>$null
    if ($LASTEXITCODE -eq 0) { $pi = "raspberry8@$h"; break }
}
if ($null -eq $pi) { Write-Host "No encuentro la Pi (raspberry8.local, 192.168.50.222 ni 172.20.10.2). Esta encendida y en la red?"; exit 1 }
Write-Host "Pi encontrada: $pi"

$sufijo = Get-Date -Format "yyyyMMdd_HHmm"
$lista = $archivos -join " "
ssh $pi "cd ~/carrito && for f in $lista; do [ -f `$f ] && cp `$f `${f%.py}_antes_$sufijo.py; done; echo respaldos listos"
foreach ($f in $archivos) { scp -q $f "${pi}:carrito/$f" }
ssh $pi "cd ~/carrito && python3 -m py_compile $lista && echo compila"

$mal = 0
foreach ($f in $archivos) {
    $local = (Get-FileHash $f -Algorithm MD5).Hash.ToLower()
    $remoto = (ssh $pi "md5sum ~/carrito/$f").Split(" ")[0]
    if ($local -eq $remoto) { Write-Host "  OK  $f" } else { Write-Host "  DISTINTO  $f"; $mal++ }
}
if ($mal -gt 0) { Write-Host "Hay archivos que no quedaron iguales: no usar todavia."; exit 1 }
Write-Host "Listo. Cierra y vuelve a abrir interfaz_carro.py en la Pi para usar el codigo nuevo."
