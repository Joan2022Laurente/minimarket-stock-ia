#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory, Position = 0)]
    [ValidateSet('deploy', 'start', 'stop', 'status', 'restart', 'backup', 'destroy')]
    [string] $Command,
    [switch] $ApproveWrite,
    [switch] $ServiceChecks
)

$ErrorActionPreference = 'Stop'

function Find-Executable([string] $Name) {
    $command = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) { return $command.Source }
    if ($Name -eq 'aws.exe') {
        return (Get-Item -LiteralPath (Join-Path $env:ProgramFiles 'Amazon/AWSCLIV2/aws.exe')).FullName
    }
    $package = Get-ChildItem -Directory -LiteralPath (Join-Path $env:LOCALAPPDATA 'Microsoft/WinGet/Packages') |
        Where-Object Name -like 'Hashicorp.Terraform*' | Select-Object -First 1
    if (!$package) { throw 'Terraform no localizado.' }
    return (Get-Item -LiteralPath (Join-Path $package.FullName $Name)).FullName
}

function Invoke-AwsJson([string[]] $Arguments, [switch] $AllowMissingInvocation) {
    $ErrorActionPreference = 'Continue'
    $lines = & $aws @Arguments --output json --no-cli-pager 2>&1
    if ($LASTEXITCODE -ne 0) {
        if ($AllowMissingInvocation -and ($lines -join ' ') -match 'InvocationDoesNotExist') { return }
        throw "Consulta u operación AWS fallida ($($Arguments[0]) $($Arguments[1])). Verifica sesión y permisos."
    }
    if ($lines) { return (($lines -join "`n") | ConvertFrom-Json) }
}

function Assert-StateAvailable {
    if ((Test-Path -LiteralPath $stateLock) -or (Get-Process -Name terraform -ErrorAction SilentlyContinue)) {
        throw 'Hay una operación Terraform en curso o un lock residual.'
    }
}

function Get-DemoInstance {
    $response = Invoke-AwsJson @('ec2', 'describe-instances', '--instance-ids', $instanceId)
    $machines = @($response.Reservations | ForEach-Object { $_.Instances })
    $owner = @($response.Reservations | Select-Object -ExpandProperty OwnerId -Unique)
    if ($machines.Count -ne 1 -or $owner.Count -ne 1 -or $owner[0] -ne $account) {
        throw 'La instancia no pertenece a la cuenta autorizada.'
    }
    $instance = $machines[0]
    $tags = @{}
    foreach ($tag in $instance.Tags) { $tags[$tag.Key] = $tag.Value }
    if ($instance.InstanceId -ne $instanceId -or $instance.VpcId -ne $outputs.vpc_id.value -or
        $instance.SubnetId -ne $outputs.public_subnet_id.value -or
        $instance.IamInstanceProfile.Arn -ne $outputs.ec2_instance_profile_arn.value -or
        @($instance.SecurityGroups).Count -ne 1 -or
        $instance.SecurityGroups[0].GroupId -ne $outputs.security_group_id.value -or
        $tags.Name -ne 'buenvecino-ec2' -or $tags.Project -ne 'BuenVecino' -or $tags.Environment -ne 'Demo') {
        throw 'La instancia no coincide con el inventario de Demo.'
    }
    return $instance
}

function Get-SSMStatus {
    $response = Invoke-AwsJson @('ssm', 'describe-instance-information', '--filters', "Key=InstanceIds,Values=$instanceId")
    if (@($response.InstanceInformationList).Count -eq 1) { return $response.InstanceInformationList[0].PingStatus }
    return 'Unregistered'
}

function Wait-SSM {
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if ((Get-SSMStatus) -eq 'Online') { return }
        Start-Sleep -Seconds 5
    }
    throw 'La instancia no quedó Online en SSM dentro del intervalo.'
}

function Invoke-HostStep([string] $Step) {
    Assert-StateAvailable
    Wait-SSM
    $line = "/usr/bin/bash /opt/buenvecino/deploy/scripts/cloud-host.sh $Step"
    $response = Invoke-AwsJson @('ssm', 'send-command', '--document-name', 'AWS-RunShellScript',
        '--instance-ids', $instanceId, '--parameters', "commands=$line",
        '--comment', "BuenVecino Demo $Step", '--timeout-seconds', '600')
    $commandId = $response.Command.CommandId
    for ($attempt = 0; $attempt -lt 120; $attempt++) {
        $job = Invoke-AwsJson @('ssm', 'get-command-invocation', '--command-id', $commandId, '--instance-id', $instanceId) -AllowMissingInvocation
        if ($job.Status -eq 'Success') {
            if ($job.StandardOutputContent) { Write-Output $job.StandardOutputContent.Trim() }
            return
        }
        if ($job.Status -in @('Cancelled', 'TimedOut', 'Failed', 'Cancelling')) {
            throw "El paso SSM $Step terminó con estado $($job.Status). Revisa la invocación en AWS."
        }
        Start-Sleep -Seconds 5
    }
    throw "La invocación $Step sigue sin resultado confirmado. Verifica su estado en AWS antes de repetirla."
}

if (($Command -in @('deploy', 'start', 'stop', 'restart', 'backup') -or $ServiceChecks) -and !$ApproveWrite) {
    throw 'Esta operación requiere autorización explícita y el parámetro -ApproveWrite.'
}
if ($ServiceChecks -and $Command -ne 'status') { throw '-ServiceChecks solo se usa con status.' }

$root = (& git -C $PSScriptRoot rev-parse --show-toplevel)
if ($LASTEXITCODE -ne 0 -or !$root) { throw 'Raíz del repositorio no encontrada.' }
$demo = Join-Path $root 'infra/environments/demo'
$stateLock = Join-Path $demo '.terraform.tfstate.lock.info'
$tf = Find-Executable 'terraform.exe'
$aws = Find-Executable 'aws.exe'
$oldEnvironment = @{}
$environment = @{
    Path = "$(Split-Path -Parent $aws);$env:Path"
    AWS_PROFILE = 'buenvecino-tf'
    AWS_REGION = 'us-east-2'
    AWS_DEFAULT_REGION = 'us-east-2'
    AWS_PAGER = ''
    AWS_CLI_AUTO_PROMPT = 'off'
}
foreach ($entry in $environment.GetEnumerator()) {
    $oldEnvironment[$entry.Key] = [Environment]::GetEnvironmentVariable($entry.Key, 'Process')
    [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, 'Process')
}

$lease = $null
try {
    if (Get-ChildItem Env: | Where-Object Name -Match '^TF_(CLI_ARGS|WORKSPACE|VAR_|DATA_DIR)') {
        throw 'Se detectaron overrides Terraform. Usa el workspace y las entradas privadas de Demo.'
    }
    $leasePath = Join-Path $demo '.terraform/cloud-operations.lock'
    $lease = [IO.File]::Open($leasePath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    Assert-StateAvailable
    if ((& $tf "-chdir=$demo" workspace show) -ne 'default' -or $LASTEXITCODE -ne 0) {
        throw 'Se requiere el workspace default.'
    }
    $inputs = Get-Content -Raw -LiteralPath (Join-Path $demo 'terraform.tfvars')
    $account = [regex]::Match($inputs, '(?m)^\s*expected_account_id\s*=\s*"(\d{12})"').Groups[1].Value
    $identity = Invoke-AwsJson @('sts', 'get-caller-identity')
    if (!$account -or $identity.Account -ne $account -or $identity.Arn -notmatch ':assumed-role/') {
        throw 'La sesión no coincide con la cuenta autorizada de Demo.'
    }
    $raw = & $tf "-chdir=$demo" output -json
    if ($LASTEXITCODE -ne 0) { throw 'No se pudieron leer los outputs Terraform.' }
    $outputs = ($raw -join "`n") | ConvertFrom-Json
    if ($outputs.aws_region.value -ne 'us-east-2') { throw 'Demo requiere Ohio.' }

    if ($Command -eq 'destroy') {
        $ErrorActionPreference = 'Continue'
        $review = & $tf "-chdir=$demo" plan -destroy -input=false -detailed-exitcode -no-color 2>&1
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        if (($review -join "`n") -match '(?i)prevent_destroy') {
            throw 'Desmantelamiento bloqueado por prevent_destroy. Exporta y verifica respaldos, y revisa una fase separada de desmantelamiento y purga.'
        }
        if ($code -notin @(0, 2)) { throw 'El plan de revisión de desmantelamiento falló.' }
        $review | Where-Object { $_ -match '^Plan:|^No changes' } | Write-Output
        return
    }

    $instanceId = $outputs.ec2_instance_id.value
    if (!$instanceId) {
        if ($Command -ne 'status') { throw 'EC2 todavía no tiene un output aplicado.' }
        Write-Output 'EC2 no aprovisionada. Los buckets persistentes Objects y Backups tienen outputs.'
        return
    }
    if ($instanceId -notmatch '^i-[a-f0-9]{17}$') { throw 'Identificador EC2 inválido.' }
    $instance = Get-DemoInstance
    switch ($Command) {
        'status' {
            $instance | Select-Object @{n='State';e={$_.State.Name}}, PublicIpAddress
            Write-Output "SSM: $(Get-SSMStatus). Objects y Backups persisten."
            if ($ServiceChecks -and $instance.State.Name -eq 'running') { Invoke-HostStep status }
        }
        'start' {
            if ($instance.State.Name -eq 'stopped') {
                Assert-StateAvailable
                $null = Invoke-AwsJson @('ec2', 'start-instances', '--instance-ids', $instanceId)
            } elseif ($instance.State.Name -notin @('running', 'pending')) { throw 'Estado no apto para iniciar.' }
            $null = Invoke-AwsJson @('ec2', 'wait', 'instance-running', '--instance-ids', $instanceId)
            $newInstance = Get-DemoInstance
            if ($newInstance.PublicIpAddress -ne $instance.PublicIpAddress) {
                Write-Output "IPv4 actual: $($newInstance.PublicIpAddress). Si existe publicación aprobada, actualizar solo el registro A de buenvecino.omarlab.dev en Cloudflare y verificar HTTPS."
            }
            Invoke-HostStep start
        }
        'stop' {
            if ($instance.State.Name -eq 'stopped') { Write-Output 'EC2 ya está detenida.'; return }
            if ($instance.State.Name -eq 'running') {
                Invoke-HostStep stop
                Assert-StateAvailable
                $null = Invoke-AwsJson @('ec2', 'stop-instances', '--instance-ids', $instanceId)
            } elseif ($instance.State.Name -ne 'stopping') { throw 'Estado no apto para detener.' }
            $null = Invoke-AwsJson @('ec2', 'wait', 'instance-stopped', '--instance-ids', $instanceId)
            Write-Output 'EC2 detenida. EBS, S3 y Supabase conservados.'
        }
        default {
            if ($instance.State.Name -ne 'running') { throw 'Esta operación requiere EC2 running.' }
            Invoke-HostStep $Command
        }
    }
} finally {
    if ($lease) { $lease.Dispose() }
    foreach ($entry in $oldEnvironment.GetEnumerator()) {
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, 'Process')
    }
}
