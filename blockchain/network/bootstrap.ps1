param(
    [string]$ChannelName = "agrovaani-channel",
    [string]$ChaincodeName = "cropchain",
    [string]$ChaincodeVersion = "1.0",
    [int]$ChaincodeSequence = 1
)

$ErrorActionPreference = "Stop"
$NetworkDir = $PSScriptRoot
$RepoRoot = (Resolve-Path (Join-Path $NetworkDir "../..")).Path
$CryptoDir = Join-Path $NetworkDir "crypto-config"
$ArtifactsDir = Join-Path $NetworkDir "channel-artifacts"
$ChaincodeDir = Join-Path $NetworkDir "../chaincode"
$FabricConfigPath = $env:FABRIC_CORE_CFG_PATH
$OriginalFabricCfgPath = $env:FABRIC_CFG_PATH
$AdminTlsCert = $env:FABRIC_ADMIN_TLS_CERT
$AdminTlsKey = $env:FABRIC_ADMIN_TLS_KEY

foreach ($tool in @("cryptogen", "configtxgen", "osnadmin", "peer", "docker")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "Required Fabric/Docker command '$tool' is not on PATH."
    }
}
if (-not $FabricConfigPath -or -not (Test-Path (Join-Path $FabricConfigPath "core.yaml"))) {
    throw "Set FABRIC_CORE_CFG_PATH to the Fabric binaries config directory containing core.yaml."
}
if (-not $AdminTlsCert -or -not (Test-Path $AdminTlsCert) -or
    -not $AdminTlsKey -or -not (Test-Path $AdminTlsKey)) {
    throw "Set FABRIC_ADMIN_TLS_CERT and FABRIC_ADMIN_TLS_KEY to a provisioned client certificate/key trusted by the orderer's admin TLS endpoint."
}

$Orgs = @(
    @{ Name="farmer"; Msp="AgroVaaniFarmerMSP"; Domain="farmer.agrovaani.com"; Port=7051 },
    @{ Name="collectioncenter"; Msp="AgroVaaniCollectionCenterMSP"; Domain="collectioncenter.agrovaani.com"; Port=8051 },
    @{ Name="transporter"; Msp="AgroVaaniTransporterMSP"; Domain="transporter.agrovaani.com"; Port=9051 },
    @{ Name="warehouse"; Msp="AgroVaaniWarehouseMSP"; Domain="warehouse.agrovaani.com"; Port=10051 },
    @{ Name="manufacturer"; Msp="AgroVaaniManufacturerMSP"; Domain="manufacturer.agrovaani.com"; Port=11051 },
    @{ Name="inspector"; Msp="AgroVaaniInspectorMSP"; Domain="inspector.agrovaani.com"; Port=12051 },
    @{ Name="retailer"; Msp="AgroVaaniRetailerMSP"; Domain="retailer.agrovaani.com"; Port=13051 },
    @{ Name="consumer"; Msp="AgroVaaniConsumerMSP"; Domain="consumer.agrovaani.com"; Port=14051 }
)

function Invoke-Fabric([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Exe failed with exit code $LASTEXITCODE"
    }
}

function Set-PeerIdentity($Org) {
    $env:CORE_PEER_LOCALMSPID = $Org.Msp
    $env:CORE_PEER_ADDRESS = "localhost:$($Org.Port)"
    $env:CORE_PEER_TLS_ENABLED = "true"
    $env:CORE_PEER_TLS_ROOTCERT_FILE = Join-Path $CryptoDir "peerOrganizations/$($Org.Domain)/peers/peer0.$($Org.Domain)/tls/ca.crt"
    $env:CORE_PEER_MSPCONFIGPATH = Join-Path $CryptoDir "peerOrganizations/$($Org.Domain)/users/Admin@$($Org.Domain)/msp"
}

Push-Location $NetworkDir
try {
    if (-not (Test-Path (Join-Path $CryptoDir "peerOrganizations/farmer.agrovaani.com/msp"))) {
        Invoke-Fabric "cryptogen" @("generate", "--config=crypto-config.yaml", "--output=crypto-config")
    }
    New-Item -ItemType Directory -Force -Path $ArtifactsDir | Out-Null
    $env:FABRIC_CFG_PATH = $NetworkDir
    Invoke-Fabric "configtxgen" @("-profile", "AgroVaaniChannelProfile", "-channelID", $ChannelName, "-outputBlock", (Join-Path $ArtifactsDir "$ChannelName.block"))

    $networkName = docker network ls --filter "name=^agrovaani_net$" --format "{{.Name}}"
    if (-not $networkName) { Invoke-Fabric "docker" @("network", "create", "agrovaani_net") }
    $composeDir = Join-Path $NetworkDir "docker"
    Invoke-Fabric "docker" @("compose", "--env-file", (Join-Path $RepoRoot ".env"), "-f", (Join-Path $composeDir "docker-compose-couchdb.yaml"), "-f", (Join-Path $composeDir "docker-compose-network.yaml"), "up", "-d")

    $ordererTlsRoot = Join-Path $CryptoDir "ordererOrganizations/orderer.agrovaani.com/orderers/orderer.agrovaani.com/tls/ca.crt"
    $genesisBlock = Join-Path $ArtifactsDir "$ChannelName.block"
    $adminTlsArgs = @("-o", "localhost:7053", "--ca-file", $ordererTlsRoot, "--client-cert", $AdminTlsCert, "--client-key", $AdminTlsKey)
    $ordererChannels = osnadmin channel list @adminTlsArgs 2>$null | ConvertFrom-Json -ErrorAction SilentlyContinue
    if ($LASTEXITCODE -ne 0 -or $ChannelName -notin @($ordererChannels.channels | ForEach-Object { $_.name })) {
        $joinArgs = @("channel", "join", "--channelID", $ChannelName, "--config-block", $genesisBlock) + $adminTlsArgs
        $joined = $false
        for ($attempt = 0; $attempt -lt 30 -and -not $joined; $attempt++) {
            try {
                Invoke-Fabric "osnadmin" $joinArgs
                $joined = $true
            } catch {
                if ($attempt -eq 29) { throw }
                Start-Sleep -Seconds 2
            }
        }
    }

    $env:FABRIC_CFG_PATH = $FabricConfigPath
    foreach ($org in $Orgs) {
        Set-PeerIdentity $org
        $channelList = peer channel list 2>&1 | Out-String
        if ($LASTEXITCODE -ne 0) { $channelList = "" }
        if ($channelList -notmatch [regex]::Escape($ChannelName)) {
            $joined = $false
            for ($attempt = 0; $attempt -lt 30 -and -not $joined; $attempt++) {
                try {
                    Invoke-Fabric "peer" @("channel", "fetch", "0", (Join-Path $ArtifactsDir "$ChannelName.block"), "-o", "localhost:7050", "--tls", "--cafile", $ordererTlsRoot)
                    Invoke-Fabric "peer" @("channel", "join", "-b", (Join-Path $ArtifactsDir "$ChannelName.block"))
                    $joined = $true
                } catch {
                    if ($attempt -eq 29) { throw }
                    Start-Sleep -Seconds 2
                }
            }
        }
    }

    $packagePath = Join-Path $ArtifactsDir "$ChaincodeName.tar.gz"
    Invoke-Fabric "peer" @("lifecycle", "chaincode", "package", $packagePath, "--path", $ChaincodeDir, "--lang", "golang", "--label", "${ChaincodeName}_${ChaincodeVersion}")
    foreach ($org in $Orgs) {
        Set-PeerIdentity $org
        Invoke-Fabric "peer" @("lifecycle", "chaincode", "install", $packagePath)
    }

    Set-PeerIdentity $Orgs[0]
    $installed = peer lifecycle chaincode queryinstalled --output json | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw "peer lifecycle chaincode queryinstalled failed." }
    $label = "${ChaincodeName}_${ChaincodeVersion}"
    $package = $installed.installed_chaincodes | Where-Object { $_.label -eq $label } | Select-Object -First 1
    if (-not $package) { throw "Installed package label '$label' was not found." }
    $packageId = $package.package_id

    foreach ($org in $Orgs) {
        Set-PeerIdentity $org
        Invoke-Fabric "peer" @("lifecycle", "chaincode", "approveformyorg", "-o", "localhost:7050", "--tls", "--cafile", $ordererTlsRoot, "--channelID", $ChannelName, "--name", $ChaincodeName, "--version", $ChaincodeVersion, "--package-id", $packageId, "--sequence", "$ChaincodeSequence")
    }

    Set-PeerIdentity $Orgs[0]
    $commitArgs = @("lifecycle", "chaincode", "commit", "-o", "localhost:7050", "--tls", "--cafile", $ordererTlsRoot, "--channelID", $ChannelName, "--name", $ChaincodeName, "--version", $ChaincodeVersion, "--sequence", "$ChaincodeSequence")
    foreach ($org in $Orgs) {
        $peerRoot = Join-Path $CryptoDir "peerOrganizations/$($org.Domain)/peers/peer0.$($org.Domain)/tls/ca.crt"
        $commitArgs += @("--peerAddresses", "localhost:$($org.Port)", "--tlsRootCertFiles", $peerRoot)
    }
    Invoke-Fabric "peer" $commitArgs

    Write-Host "Channel '$ChannelName' and chaincode '$ChaincodeName' are deployed."
    Write-Host "Generated identities and channel artifacts are credentials; keep them out of source control."
}
finally {
    Pop-Location
    $env:FABRIC_CFG_PATH = $OriginalFabricCfgPath
}
