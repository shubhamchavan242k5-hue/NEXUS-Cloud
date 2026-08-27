import pathlib

upload = pathlib.Path('django_backend/templates/upload.html')
upload.write_text('''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>NEXUS CLOUD | Upload Files</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@500&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{background:#0a0e17;color:#e2e8f0;font-family:Inter,sans-serif;display:flex;align-items:center;justify-content:center;min-height:100vh;position:relative}
body::before{content:'';position:absolute;top:-200px;right:-200px;width:600px;height:600px;background:radial-gradient(circle,rgba(96,165,250,0.06) 0%,transparent 70%);pointer-events:none}
body::after{content:'';position:absolute;bottom:-150px;left:-100px;width:400px;height:400px;background:radial-gradient(circle,rgba(167,139,250,0.05) 0%,transparent 70%);pointer-events:none}
.upload-card{width:100%;max-width:520px;background:rgba(30,41,59,0.5);border:1px solid rgba(255,255,255,0.06);border-radius:20px;padding:40px;position:relative;z-index:1;backdrop-filter:blur(20px)}
.header{display:flex;align-items:center;justify-content:space-between;margin-bottom:28px}
.brand{font-size:18px;font-weight:900}.brand b{color:#60a5fa}
.back-link{font-size:13px;color:#64748b;text-decoration:none;transition:.2s}.back-link:hover{color:#e2e8f0}
.title{font-size:24px;font-weight:800;margin-bottom:6px}
.desc{font-size:13px;color:#64748b;margin-bottom:28px}
.drop-zone{border:2px dashed rgba(255,255,255,0.1);border-radius:16px;padding:50px 30px;text-align:center;cursor:pointer;transition:.3s;position:relative}
.drop-zone:hover{border-color:#60a5fa;background:rgba(96,165,250,0.04)}
.drop-zone.active{border-color:#34d399;background:rgba(52,211,153,0.06);transform:scale(1.01)}
.drop-icon{font-size:48px;margin-bottom:16px;opacity:0.6}
.drop-text{font-size:15px;font-weight:600;color:#f1f5f9;margin-bottom:6px}
.drop-sub{font-size:12px;color:#475569}
.drop-zone input[type=file]{position:absolute;inset:0;opacity:0;cursor:pointer}
.file-list{margin-top:16px;display:none}
.file-item{display:flex;justify-content:space-between;align-items:center;padding:10px 14px;background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.06);border-radius:8px;margin-bottom:6px;font-size:13px}
.file-name{font-weight:600;color:#f1f5f9;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:70%}
.file-size{font-family:JetBrains Mono,monospace;font-size:11px;color:#64748b}
.upload-btn{width:100%;padding:14px;background:linear-gradient(135deg,#60a5fa,#3b82f6);color:#0a0e17;border:none;border-radius:10px;font-size:15px;font-weight:800;cursor:pointer;transition:.3s;margin-top:16px;display:none;font-family:Inter,sans-serif}
.upload-btn:hover{background:linear-gradient(135deg,#93c5fd,#60a5fa);transform:translateY(-2px);box-shadow:0 12px 30px rgba(96,165,250,0.3)}
.upload-btn:disabled{opacity:0.5;cursor:not-allowed;transform:none}
.progress-wrap{margin-top:16px;display:none}
.progress-info{display:flex;justify-content:space-between;font-size:12px;color:#64748b;margin-bottom:6px}
.progress-bar{height:6px;background:rgba(255,255,255,0.06);border-radius:3px;overflow:hidden}
.progress-fill{height:100%;background:linear-gradient(90deg,#60a5fa,#34d399);border-radius:3px;transition:.3s;width:0%}
.success-msg{text-align:center;padding:30px;display:none}
.success-icon{font-size:48px;margin-bottom:12px}
.success-title{font-size:18px;font-weight:700;color:#34d399;margin-bottom:6px}
.success-desc{font-size:13px;color:#64748b}
.success-btn{display:inline-block;margin-top:16px;padding:10px 28px;background:rgba(96,165,250,0.1);border:1px solid rgba(96,165,250,0.2);border-radius:8px;color:#60a5fa;font-weight:600;font-size:13px;text-decoration:none;transition:.2s}.success-btn:hover{background:rgba(96,165,250,0.2)}
</style>
</head>
<body>
<div class="upload-card">
  <div class="header">
    <div class="brand"><b>NEXUS</b> CLOUD</div>
    <a href="/" class="back-link">&larr; Dashboard</a>
  </div>
  <div id="uploadSection">
    <div class="title">Upload Files</div>
    <div class="desc">Files are encrypted with AES-256 and replicated across 3 storage nodes.</div>
    <div class="drop-zone" id="dropZone">
      <div class="drop-icon">&#128193;</div>
      <div class="drop-text" id="dropText">Drag &amp; drop files here</div>
      <div class="drop-sub">or click to browse &bull; supports all file types</div>
      <input type="file" name="files" id="fileInput" multiple>
    </div>
    <div class="file-list" id="fileList"></div>
    <button class="upload-btn" id="uploadBtn">&#128274; Encrypt &amp; Upload</button>
  </div>
  <div class="progress-wrap" id="progressWrap">
    <div class="progress-info">
      <span>Encrypting &amp; uploading...</span>
      <span id="percent">0%</span>
    </div>
    <div class="progress-bar"><div class="progress-fill" id="progressFill"></div></div>
  </div>
  <div class="success-msg" id="successMsg">
    <div class="success-icon">&#9989;</div>
    <div class="success-title">Upload Complete!</div>
    <div class="success-desc">Your files are encrypted and stored across the cluster.</div>
    <a href="/" class="success-btn">&larr; Back to Dashboard</a>
  </div>
</div>
<script>
var fileInput=document.getElementById("fileInput");
var fileList=document.getElementById("fileList");
var uploadBtn=document.getElementById("uploadBtn");
var dropZone=document.getElementById("dropZone");
var dropText=document.getElementById("dropText");
dropZone.addEventListener("dragover",function(e){e.preventDefault();dropZone.classList.add("active")});
dropZone.addEventListener("dragleave",function(){dropZone.classList.remove("active")});
dropZone.addEventListener("drop",function(e){e.preventDefault();dropZone.classList.remove("active");fileInput.files=e.dataTransfer.files;showFiles()});
fileInput.addEventListener("change",showFiles);
function showFiles(){
  fileList.innerHTML="";
  if(fileInput.files.length>0){
    dropText.textContent=fileInput.files.length+" file(s) selected";
    dropZone.style.borderColor="#34d399";
    for(var i=0;i<fileInput.files.length;i++){
      var f=fileInput.files[i];
      var div=document.createElement("div");
      div.className="file-item";
      var size=f.size<1024?f.size+" B":f.size<1048576?(f.size/1024).toFixed(1)+" KB":(f.size/1048576).toFixed(1)+" MB";
      div.innerHTML='<span class="file-name">'+f.name+'</span><span class="file-size">'+size+'</span>';
      fileList.appendChild(div);
    }
    fileList.style.display="block";
    uploadBtn.style.display="block";
  }
}
uploadBtn.onclick=function(){
  var formData=new FormData();
  for(var i=0;i<fileInput.files.length;i++){formData.append("files",fileInput.files[i])}
  var xhr=new XMLHttpRequest();
  document.getElementById("progressWrap").style.display="block";
  uploadBtn.disabled=true;
  uploadBtn.textContent="Uploading...";
  xhr.upload.addEventListener("progress",function(e){
    if(e.lengthComputable){
      var pct=Math.round((e.loaded/e.total)*100);
      document.getElementById("progressFill").style.width=pct+"%";
      document.getElementById("percent").textContent=pct+"%";
    }
  });
  xhr.onreadystatechange=function(){
    if(xhr.readyState==4){
      document.getElementById("uploadSection").style.display="none";
      document.getElementById("progressWrap").style.display="none";
      document.getElementById("successMsg").style.display="block";
    }
  };
  xhr.open("POST","/api/v1/files/upload/",true);
  xhr.send(formData);
};
</script>
</body>
</html>''', encoding='utf-8')
print('Upload template written')
