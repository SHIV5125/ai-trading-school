# Tiny local web server (this PC only). Serves the app and saves progress to data\state.json.
$port = 8765
$root = $PSScriptRoot
$stateFile = Join-Path $root 'data\state.json'
New-Item -ItemType Directory -Force (Join-Path $root 'data') | Out-Null
$files = @{ '/' = 'index.html'; '/engine.js' = 'engine.js'; '/worker.js' = 'worker.js'; '/app.js' = 'app.js' }
$types = @{ '.html' = 'text/html; charset=utf-8'; '.js' = 'text/javascript; charset=utf-8' }
$utf8 = New-Object System.Text.UTF8Encoding $false
$listener = New-Object System.Net.HttpListener
$listener.Prefixes.Add("http://localhost:$port/")
$listener.Start()
Write-Host "AI Trading School is running at http://localhost:$port  (close this window to stop)"
while ($listener.IsListening) {
  $ctx = $listener.GetContext(); $req = $ctx.Request; $res = $ctx.Response
  try {
    $path = $req.Url.AbsolutePath; $body = [byte[]]@(); $res.Headers['Cache-Control'] = 'no-store'
    if ($path -eq '/state' -and $req.HttpMethod -eq 'GET') {
      $res.ContentType = 'application/json; charset=utf-8'
      if (Test-Path $stateFile) { $body = [IO.File]::ReadAllBytes($stateFile) } else { $body = $utf8.GetBytes('null') }
    } elseif ($path -eq '/state' -and $req.HttpMethod -eq 'POST') {
      # Only our own page may save.
      if ($req.Headers['Origin'] -ne "http://localhost:$port" -or $req.ContentLength64 -gt 5MB) { $res.StatusCode = 403 }
      else {
        $text = (New-Object IO.StreamReader($req.InputStream, $utf8)).ReadToEnd()
        $null = $text | ConvertFrom-Json
        if (Test-Path $stateFile) { Copy-Item $stateFile "$stateFile.bak" -Force }
        [IO.File]::WriteAllText($stateFile, $text, $utf8); $res.StatusCode = 204
      }
    } elseif ($files.ContainsKey($path)) {
      $f = Join-Path $root $files[$path]; $res.ContentType = $types[[IO.Path]::GetExtension($f)]; $body = [IO.File]::ReadAllBytes($f)
    } else { $res.StatusCode = 404 }
    if ($body.Length) { $res.ContentLength64 = $body.Length; $res.OutputStream.Write($body, 0, $body.Length) }
  } catch { Write-Host "Request failed: $_"; try { $res.StatusCode = 500 } catch {} }
  finally { try { $res.Close() } catch {} }
}
