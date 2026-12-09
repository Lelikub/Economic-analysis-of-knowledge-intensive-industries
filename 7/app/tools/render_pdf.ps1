param([Parameter(Mandatory=$true)][string]$PdfPath,[Parameter(Mandatory=$true)][string]$OutputDirectory,[int]$FirstPage=1,[int]$LastPage=999)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] | Out-Null
[Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.DataReader,Windows.Storage.Streams,ContentType=WindowsRuntime] | Out-Null
$operationMethod = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
$actionMethod = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and -not $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1
function Await-Operation($Operation, [Type]$ResultType) {
    $netTask = $operationMethod.MakeGenericMethod($ResultType).Invoke($null,@($Operation))
    $netTask.Wait()
    return $netTask.Result
}
function Await-Action($Action) {
    $netTask = $actionMethod.Invoke($null,@($Action))
    $netTask.Wait()
}
$pdfFull = (Resolve-Path -LiteralPath $PdfPath).Path
$appFull = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$outputFull = [System.IO.Path]::GetFullPath($OutputDirectory)
if (-not $outputFull.StartsWith((Split-Path -Parent $pdfFull)+[System.IO.Path]::DirectorySeparatorChar,[System.StringComparison]::OrdinalIgnoreCase)) { throw 'Output must stay within the PDF directory' }
New-Item -ItemType Directory -Path $outputFull -Force | Out-Null
$file = Await-Operation ([Windows.Storage.StorageFile]::GetFileFromPathAsync($pdfFull)) ([Windows.Storage.StorageFile])
$pdf = Await-Operation ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
for ($pageIndex=$FirstPage-1; $pageIndex -lt [Math]::Min($LastPage,$pdf.PageCount); $pageIndex++) {
    $page = $pdf.GetPage($pageIndex)
    $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
    $options = New-Object Windows.Data.Pdf.PdfPageRenderOptions
    $options.DestinationWidth = 1190
    Await-Action ($page.RenderToStreamAsync($stream,$options))
    $reader = New-Object Windows.Storage.Streams.DataReader ($stream.GetInputStreamAt(0))
    $null = Await-Operation ($reader.LoadAsync([uint32]$stream.Size)) ([uint32])
    $bytes = New-Object byte[] ([int]$stream.Size)
    $reader.ReadBytes($bytes)
    [System.IO.File]::WriteAllBytes((Join-Path $outputFull ('page_{0:D2}.png' -f ($pageIndex+1))),$bytes)
    $reader.Dispose(); $stream.Dispose(); $page.Dispose()
}
Write-Output ('Rendered {0} PDF pages' -f [Math]::Max(0, [Math]::Min($LastPage,$pdf.PageCount) - $FirstPage + 1))

