<#
.SYNOPSIS
  Build Z5iiPtpBridge.exe locally from open-source Z5iiPtpBridge.cs on Windows 10/11
  with ZERO Windows SDK or Visual Studio required (uses built-in .NET Framework 4 + System32 WPD typelibs).
#>
param([switch]$IfNeeded)
$ErrorActionPreference = 'Stop'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$cs = Join-Path $dir 'Z5iiPtpBridge.cs'
$apiDll = Join-Path $dir 'Interop.PortableDeviceApiLib.dll'
$typesDll = Join-Path $dir 'Interop.PortableDeviceTypesLib.dll'
$outExe = Join-Path $dir 'Z5iiPtpBridge.exe'

if ($IfNeeded -and (Test-Path -LiteralPath $outExe) -and
        (Test-Path -LiteralPath $apiDll) -and (Test-Path -LiteralPath $typesDll) -and
        (Get-Item -LiteralPath $cs).LastWriteTimeUtc -le (Get-Item -LiteralPath $outExe).LastWriteTimeUtc) {
    return
}

$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) {
    throw "Built-in .NET Framework 4 compiler not found at $csc"
}

Write-Host '[1/2] Generating WPD COM interop assemblies from local Windows System32...'
Add-Type -TypeDefinition @"
using System;
using System.Reflection;
using System.Reflection.Emit;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

public static class TlbGen {
    [DllImport("oleaut32.dll", CharSet = CharSet.Unicode)]
    private static extern int LoadTypeLibEx(string szFile, int regkind, out ITypeLib pptlib);

    private class Sink : ITypeLibImporterNotifySink {
        public void ReportEvent(ImporterEventKind kind, int code, string msg) {}
        public Assembly ResolveRef(object typeLib) { return null; }
    }

    public static void Convert(string sysDll, string asmFile, string ns) {
        ITypeLib tlb;
        int hr = LoadTypeLibEx(sysDll, 2, out tlb);
        if (hr != 0) throw new COMException("LoadTypeLibEx failed for " + sysDll, hr);
        var conv = new TypeLibConverter();
        AssemblyBuilder ab = conv.ConvertTypeLibToAssembly(
            tlb, asmFile, TypeLibImporterFlags.None, new Sink(), null, null, ns, null
        );
        ab.Save(System.IO.Path.GetFileName(asmFile));
    }
}
"@

Push-Location $dir
try {
    [TlbGen]::Convert((Join-Path $env:WINDIR 'System32\PortableDeviceTypes.dll'), $typesDll, 'Interop.PortableDeviceTypesLib')
    [TlbGen]::Convert((Join-Path $env:WINDIR 'System32\PortableDeviceApi.dll'), $apiDll, 'Interop.PortableDeviceApiLib')
    Write-Host '[2/2] Compiling Z5iiPtpBridge.exe...'
    & $csc /nologo /optimize+ /platform:x64 /target:exe `
        "/r:$apiDll" "/r:$typesDll" `
        "/out:$outExe" "$cs"
    if ($LASTEXITCODE -ne 0) { throw "csc.exe failed with exit code $LASTEXITCODE" }
    Write-Host "[OK] Built $outExe"
} finally {
    Pop-Location
}
