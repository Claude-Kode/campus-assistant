param(
    [string]$SdkRoot = $env:ANDROID_SDK_ROOT
)

$ErrorActionPreference = "Stop"
if (-not $SdkRoot) {
    $SdkRoot = Join-Path $env:LOCALAPPDATA "Android\Sdk"
}
if (-not (Test-Path -LiteralPath $SdkRoot)) {
    throw "Android SDK not found: $SdkRoot (set ANDROID_SDK_ROOT or pass -SdkRoot)"
}

$app = Join-Path $PSScriptRoot "app"
$build = Join-Path $PSScriptRoot "build"
$androidJar = Join-Path $SdkRoot "platforms\android-34\android.jar"
if (-not (Test-Path -LiteralPath $androidJar)) {
    throw "platforms;android-34 not found in $SdkRoot"
}
$buildTools = Get-ChildItem (Join-Path $SdkRoot "build-tools") -Directory |
    Sort-Object Name -Descending | Select-Object -First 1
if (-not $buildTools) {
    throw "build-tools not found in $SdkRoot"
}
$bt = $buildTools.FullName
$aapt2 = Join-Path $bt "aapt2.exe"
$d8 = Join-Path $bt "d8.bat"
$zipalign = Join-Path $bt "zipalign.exe"
$apksigner = Join-Path $bt "apksigner.bat"

$javaHome = $env:JAVA_HOME
if (-not $javaHome -or -not (Test-Path -LiteralPath (Join-Path $javaHome "bin\javac.exe"))) {
    $javaHome = ""
    $javaRoots = @("$env:ProgramFiles\Java", "$env:ProgramFiles\Eclipse Adoptium", "$env:ProgramFiles\Microsoft")
    foreach ($root in $javaRoots) {
        if (-not (Test-Path -LiteralPath $root)) { continue }
        $candidate = Get-ChildItem -LiteralPath $root -Directory -ErrorAction SilentlyContinue |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName "bin\javac.exe") } |
            Sort-Object Name -Descending | Select-Object -First 1
        if ($candidate) {
            $javaHome = $candidate.FullName
            break
        }
    }
}
if (-not $javaHome) {
    throw "JDK not found, set JAVA_HOME"
}
$javac = Join-Path $javaHome "bin\javac.exe"
$keytool = Join-Path $javaHome "bin\keytool.exe"
$env:JAVA_HOME = $javaHome

if (Test-Path -LiteralPath $build) {
    Remove-Item -LiteralPath $build -Recurse -Force
}
New-Item -ItemType Directory -Force -Path (Join-Path $build "gen"), (Join-Path $build "classes"), (Join-Path $build "dex") | Out-Null

& $aapt2 compile --dir (Join-Path $app "res") -o (Join-Path $build "res.zip")
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

& $aapt2 link -o (Join-Path $build "base.apk") -I $androidJar --manifest (Join-Path $app "AndroidManifest.xml") --java (Join-Path $build "gen") --min-sdk-version 26 --target-sdk-version 34 --version-code 1 --version-name 1.0 (Join-Path $build "res.zip")
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

$javaFiles = @(Get-ChildItem (Join-Path $app "java"), (Join-Path $build "gen") -Recurse -Filter *.java | ForEach-Object { $_.FullName })
& $javac -encoding UTF-8 --release 11 -classpath $androidJar -d (Join-Path $build "classes") @javaFiles
if ($LASTEXITCODE -ne 0) { throw "javac failed" }

$classFiles = @(Get-ChildItem (Join-Path $build "classes") -Recurse -Filter *.class | ForEach-Object { $_.FullName })
& $d8 --lib $androidJar --min-api 26 --output (Join-Path $build "dex") @classFiles
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }

Add-Type -AssemblyName System.IO.Compression.FileSystem
$apk = Join-Path $build "base.apk"
$zip = [System.IO.Compression.ZipFile]::Open($apk, [System.IO.Compression.ZipArchiveMode]::Update)
[System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
    $zip,
    (Join-Path $build "dex\classes.dex"),
    "classes.dex",
    [System.IO.Compression.CompressionLevel]::NoCompression
) | Out-Null
$zip.Dispose()

& $zipalign -f -p 4 $apk (Join-Path $build "aligned.apk")
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

$keystore = Join-Path $PSScriptRoot "debug.keystore"
if (-not (Test-Path -LiteralPath $keystore)) {
    & $keytool -genkeypair -keystore $keystore -storepass android -alias androiddebugkey -keypass android -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Android Debug,O=Android,C=US" -noprompt 2>$null
}
$outApk = Join-Path $build "camp-calendar-debug.apk"
& $apksigner sign --ks $keystore --ks-pass pass:android --key-pass pass:android --out $outApk (Join-Path $build "aligned.apk")
if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }
Write-Output "Built: $outApk"
