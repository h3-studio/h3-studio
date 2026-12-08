# H3 Video Studio / H3 動画スタジオ

English | [日本語](#日本語) | [简体中文](#简体中文) | [한국어](#한국어)

## English

H3 Video Studio is a Windows app that makes **videos with sound** in batches with MiniMax H3:
just choose a folder of images and write prompts. Everything runs on your own PC,
so there are no usage fees.

### Requirements

| Item | What you need |
| --- | --- |
| OS | Windows 10 / 11 (64-bit) |
| Graphics card | NVIDIA GeForce RTX or similar with 12GB+ VRAM (tested: RTX 4070 SUPER 12GB) |
| Memory (RAM) | 64GB or more |
| Free disk space | 60GB or more (an SSD inside your PC is recommended; on an external hard drive, loading the models takes a long time) |
| Internet | Only for the first setup (and when using translation) |

Rough speed: one 0.4MP, 5-second video takes about 4 minutes (on an RTX 4070 SUPER).

### Getting started

1. Download `H3VideoStudio.exe` from [Releases](../../releases).
2. Double-click it to open. If "Windows protected your PC" appears,
   click "More info" → "Run anyway" (this appears because the app is not digitally signed).
3. In the setup window, choose the install folder, then click "Check this PC" → "Start setup".
   Before setup starts, a window asks you to confirm the install folder.
   ComfyUI and the H3 models (about 50GB) are downloaded and installed automatically. If you stop partway, the next run picks up where it left off.
4. Finally, one test video is made. If that works, setup is complete.

### How to use

1. Choose a folder of images (for example with "Choose from images…").
2. Write prompts in the boxes (one box = one prompt; if you describe the sound as well as the picture, the sound is made too).
   Instructions you want on every video (for example: the whole body is visible, the camera does not move) can go in
   "Text added to the end of every prompt (shared)" below the boxes; it is added to the end of every prompt.
3. Choose the size, length and quality, then click "Make videos". When it finishes, a Windows notification tells you.
   The notification text differs depending on whether everything finished, you stopped it, some videos failed, or it stopped because of an error.

Videos are saved in a `videos` folder inside the chosen image folder (or in the output folder you set), and merged videos go into a `merged` folder inside it. If you turn off saving inside the image folder, the default output folder is `output` inside the install folder.
Existing `動画` and `まとめ` folders from earlier versions keep being used as they are.

Main features: the prompt library (save prompts you use often), ○/× ratings and a rating summary, several videos from one image,
"Chain clips" (continue from the last frame of the previous video), merging and joining videos and removing audio,
stopping partway and skipping a single video.

### Speed (Normal / Fast / Fastest)

Choose how videos are made with "Speed" (standard size, about 5 seconds; measured on an RTX 4070 SUPER).

| Speed | Time | Best for |
| --- | --- | --- |
| Normal | about 4 min | Any kind of image |
| Fast | about 1 min 20 s | Photos |
| Fastest | about 50 s | Photos, quick tests |

Fast and Fastest use pi-H3 1.5 (Lakonik/pi-H3 and ComfyUI-piFlow). Illustrations may turn photo-like, so make illustrations with "Normal".
In Fast and Fastest, the app reshapes your prompt into a fixed format before using it, so the camera does not zoom in on its own even with a short prompt.

If you used v1.1 or earlier, ComfyUI is updated the first time you open v1.2 (about 6GB download; your existing models of about 40GB are kept).

### Language

On first start, the app uses the Windows display language (English if it is not one of the languages below).
You can change it from the "Language" menu: 日本語 / English / 简体中文 / 한국어.
When you change it, the app asks to reopen (if videos are being made, the change applies the next time you open the app). In the setup window, the language list is at the very top.

### Prompts in English work best

H3 is best at making exactly what you write in English. Other languages also work, but things you wrote may be left out
or a different scene may be made. In a small test, three videos were made under the same conditions in each language:
all three English prompts came out as written, while of the three Japanese prompts only one came out as written,
one was missing an object and one became a different scene (only a few samples, so treat this as a rough guide).

- Japanese: 雨の夜の通りで、赤い傘をさした人と黒い猫
- English: `A rainy night street, a person holding a red umbrella and a black cat`

If English is hard for you, tick the **"Translate prompts into English before making videos (uses a free online translator)"** checkbox (off by default).

- When it is on, non-English text (Japanese, Chinese, Korean, accented letters, etc.) is translated into English when you click "Make videos". Lines written only in plain a–z letters are treated as English and left as they are. The boxes keep your original text.
- **When it is on, the text of your prompts (including the shared text added to the end) is sent to an online translation service (Google Translate's free endpoint, or MyMemory when that is unavailable).**
  For anything you do not want others to see, leave it off and write in English, or translate it yourself. Images are never sent.
- Sentences translated once are remembered in `data\ja_cache.json`, so the same sentence is not sent again.
- If translation is unavailable (no internet connection, etc.), the app tells you and does not start.

### Troubleshooting

- **It does not start / closes right away** … A message appears on screen. The detailed reason is in `startup.log` in the `logs` folder of the install folder.
- **Setup fails** … Follow the on-screen instructions and click "Resume". If that does not help, see `setup.log` in the `logs` folder.
- **"Stopped (please reopen the app)" appears** … ComfyUI could not start. Reopen the app.
  If that does not help, see `comfyui.log` under "Help" → "Open logs folder".
  Updating your NVIDIA driver to the latest version may fix it.
- **Only the first video after opening the app takes a long time** … The models (about 40GB) are being loaded. If the install folder is on an external hard drive, this can take about 20 minutes. From the second video on it is faster.
- **It stops partway / is very slow** … Memory (64GB) or graphics card memory (12GB) may be insufficient.
  Try size "0.4 (standard)" and length "5".
- **The download was cut off** … Click "Resume" to continue where it left off.
- **I want to remove the app** … Delete the folder you chose during setup (for example `D:\H3VideoStudio`) and the EXE,
  and also delete the folder `%APPDATA%\H3動画スタジオ` (it holds `home.txt`, which remembers the install folder, and `lang.txt`, which remembers the language). Then everything is back as before.

### Build it yourself (for developers)

You need Python 3.10 and the development packages (pytest, PyInstaller, Pillow).

```powershell
py -3.10 -m pip install -r requirements-dev.txt
```

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
# To change the output folder and Python
powershell -ExecutionPolicy Bypass -File build.ps1 -Out D:\h3build -Python "C:\Path\To\python.exe"
```

`-Out` defaults to `%LOCALAPPDATA%\h3studio_build`. If `-Python` is omitted, `py -3.10` is used, or `python` if that is not available.
The tests run first, and only if they pass is `<output folder>\dist\H3動画スタジオ.exe` built.

### License

This app is under the MIT License ([LICENSE](LICENSE)).
The video model MiniMax H3 is under the MiniMax H3 Community License.
For other software used, see [THIRD_PARTY.md](THIRD_PARTY.md).
This app is an independent personal project and is not affiliated with MiniMax.

Found a translation mistake? Please open an Issue.

## 日本語

画像の入ったフォルダを選んでプロンプトを書くだけで、MiniMax H3 を使って
**音声付きの動画**をまとめて作る Windows アプリです。すべて自分の PC の中で動くので、
利用料はかかりません。

### 必要な PC

| 項目 | 必要なもの |
| --- | --- |
| OS | Windows 10 / 11（64bit） |
| グラフィックボード | NVIDIA GeForce RTX など、メモリ12GB以上（確認済み: RTX 4070 SUPER 12GB） |
| メモリ | 64GB 以上 |
| ディスクの空き | 60GB 以上（PC の中の SSD をおすすめします。外付けのハードディスクだとモデルの読み込みに時間がかかります） |
| インターネット | はじめの準備のときだけ（翻訳を使うときは、そのときも） |

目安: 0.4MP・5秒の動画1本が約4分（RTX 4070 SUPER の場合）。

### はじめ方

1. [Releases](../../releases) から `H3VideoStudio.exe`（表示名「H3動画スタジオ」）をダウンロードします。
2. ダブルクリックで開きます。「Windows によって PC が保護されました」と出たら、
   「詳細情報」→「実行」を押してください（電子署名をしていないため出ます）。
3. 準備画面で置き場所を選び、「PCを調べる」→「準備を始める」を押します。始める前に置き場所を確かめる画面が出ます。
   ComfyUI と H3 のモデル（約50GB）を自動でダウンロードして置きます。途中で止めても続きから取れます。
4. 最後に試しの動画を1本作って、動けば準備完了です。

### 使い方

1. 「画像から選ぶ…」などで、画像の入ったフォルダを選びます。
2. 枠にプロンプトを書きます（枠1つ＝プロンプト1つ。映像だけでなく音も書くと、一緒に作られます）。
   全部の動画に共通で付けたい指示（例: 全身が映る・カメラを動かさない）は、枠の下の
   「全部のプロンプトの末尾に足す文（共通）」に書くと、どのプロンプトにも末尾に足されます。
3. 大きさ・秒数・品質を選んで「動画を作る」を押します。終わると Windows の通知でお知らせします。
   通知は、全部できたとき・中止したとき・一部の動画が失敗したとき・エラーで止まったときで文言が変わります。

動画は、選んだ画像フォルダの中に作る `videos` フォルダ（または指定した保存先）に、まとめた動画はその中の `merged` フォルダに保存します。
画像フォルダの中に保存しない設定にしたときの既定の保存先は、置き場所の中の `output` フォルダです。
前の版で作られた「動画」「まとめ」フォルダがあれば、そのまま使われます。

主な機能: 保管庫（よく使うプロンプトを保存）、○×の評価と集計、1枚の画像から何本も作る、
前の動画の最後の場面から続きを作る「つなげて作る」、動画をまとめる・繋げる・音を消す、
途中で止める・1本だけ飛ばす。

### 速さ（ふつう・高速・最速）

「速さ」で作り方を選べます（標準の大きさ・5秒の目安。RTX 4070 SUPER で計った値）。

| 速さ | 目安 | 向いているもの |
| --- | --- | --- |
| ふつう | 約4分 | どんな画像でも |
| 高速 | 約1分20秒 | 写真 |
| 最速 | 約50秒 | 写真・試し作り |

高速と最速は pi-H3 1.5（Lakonik/pi-H3・ComfyUI-piFlow）を使います。絵（イラスト）の画像は写真のように変わることがあるので、絵は「ふつう」で作ってください。
高速・最速では、短い文でもカメラが勝手に寄らないよう、アプリが文を決まった書式に整えてから使います。

v1.1 以前から使っている人は、v1.2 を初めて開いたときに ComfyUI を新しくします（約6GB のダウンロード。今のモデル約40GB はそのまま使います）。

### 画面の言語

はじめて開いたときは Windows の表示言語に合わせます（下の4つ以外のときは English）。
メニューの「言語 / Language」で 日本語 / English / 简体中文 / 한국어 に変えられます。
変えると、アプリを開き直すか確かめる画面が出ます（動画を作っている途中なら、次に開いたときから切り替わります）。準備画面では、一番上の欄で選べます。

### プロンプトは英語がおすすめです

H3 は英語で書いたとおりに作るのが得意です。日本語でも動きますが、書いたものが抜けたり、
別の場面になったりすることがあります。試しに同じ条件で3つ作り比べたところ、英語は3つとも書いたとおりでしたが、
日本語は1つだけ書いたとおり、1つは物が1つ抜け、1つは別の場面になりました（少ない数の比べなので目安です）。

- 日本語: 雨の夜の通りで、赤い傘をさした人と黒い猫
- 英語: `A rainy night street, a person holding a red umbrella and a black cat`

英語が苦手なときは、枠の外にある **「作る前にプロンプトを英語に訳す（インターネットの無料翻訳を使います）」**
にチェックを入れてください（はじめはオフです）。

- オンにすると、「動画を作る」を押したときに、英語以外の文字（日本語・中国語・韓国語・アクセント付きの文字など）を含む部分を英語にしてから作ります。半角の a〜z だけで書いた行は英語とみなして、そのままにします。枠には書いた文がそのまま残ります。
- **オンのときは、プロンプトの文章（全部のプロンプトの末尾に足す文も含みます）がインターネット上の翻訳サービス（Google 翻訳の無料の窓口、使えないときは MyMemory）へ送られます。**
  人に知られたくない内容は、オフのまま英語で書くか、自分で訳してください。画像は送られません。
- 一度訳した文は `data\ja_cache.json` に覚えておくので、同じ文は2回目から送りません。
- 翻訳が使えない（ネットにつながらない等）ときは、作り始めずにお知らせします。

### よくある困りごと

- **起動しない・すぐ閉じる** … 画面にメッセージが出ます。置き場所の `logs` フォルダの `startup.log` に詳しい理由が残っています。
- **準備が失敗する** … 画面の案内に従って「続きから始める」を押してください。直らないときは `logs` フォルダの `setup.log` を見てください。
- **「止まっています」と出る** … ComfyUI が起動できませんでした。アプリを開き直してください。
  直らないときは「ヘルプ」→「ログのフォルダを開く」の `comfyui.log` を見てください。
  NVIDIA のドライバを最新にすると直ることがあります。
- **アプリを開いて最初の1本だけ時間がかかる** … モデル（約40GB）を読み込むためです。置き場所が外付けのハードディスクだと20分ほどかかることがあります。2本目からは速くなります。
- **途中で止まる・とても遅い** … メモリ（64GB）やグラフィックボードのメモリ（12GB）が足りない可能性があります。
  大きさを「0.4 (標準)」、秒数を「5」にして試してください。
- **ダウンロードが途中で切れた** … 「続きから始める」を押すと、続きから取ります。
- **アプリを消したい** … 準備で選んだフォルダ（例 `D:\H3VideoStudio`）と EXE を消し、
  `%APPDATA%\H3動画スタジオ` フォルダ（置き場所を覚えている `home.txt` と、画面の言語を覚えている `lang.txt` が入っています）も消せば元どおりです。

### 自分で EXE を作る（開発者向け）

Python 3.10 と、開発用の部品（pytest・PyInstaller・Pillow）が要ります。

```powershell
py -3.10 -m pip install -r requirements-dev.txt
```

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
# 出力先と Python を変えるとき
powershell -ExecutionPolicy Bypass -File build.ps1 -Out D:\h3build -Python "C:\Path\To\python.exe"
```

`-Out` の既定は `%LOCALAPPDATA%\h3studio_build`、`-Python` を省くと `py -3.10`、なければ `python` を使います。
先にテストを流し、通ったときだけ `<出力先>\dist\H3動画スタジオ.exe` を作ります。

### ライセンス

このアプリは MIT ライセンスです（[LICENSE](LICENSE)）。
動画を作るモデル MiniMax H3 は MiniMax H3 Community License に従います。
ほかに使っているソフトは [THIRD_PARTY.md](THIRD_PARTY.md) を見てください。
このアプリは MiniMax とは関係のない個人の作品です。

訳の間違いは Issue で教えてください。

## 简体中文

H3 视频工作室是一款 Windows 应用：只需选择装有图片的文件夹并写好提示词，就能用 MiniMax H3 批量生成**带声音的视频**。
全部在你自己的电脑上运行，不需要任何使用费。

### 电脑要求

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10 / 11（64 位） |
| 显卡 | NVIDIA GeForce RTX 等，显存 12GB 以上（已验证：RTX 4070 SUPER 12GB） |
| 内存 | 64GB 以上 |
| 磁盘可用空间 | 60GB 以上（推荐使用电脑内置 SSD；如放在外置硬盘上，加载模型会很慢） |
| 网络 | 仅在首次准备时需要（使用翻译时也需要） |

### 开始使用

1. 从 [Releases](../../releases) 下载 `H3VideoStudio.exe`。
2. 双击打开。如果出现“Windows 已保护你的电脑”，请点击“更多信息”→“仍要运行”（因为应用没有数字签名）。
3. 在准备窗口中选择安装位置，然后点击“检查电脑”→“开始准备”。会自动下载并安装 ComfyUI 和 H3 模型（约 50GB）。中途停止后，下次会从中断处继续。
4. 最后会生成一个测试视频，能正常生成即表示准备完成。

### 速度（普通・快速・极速）

可以通过“速度”选择生成方式（标准尺寸、约 5 秒的视频；在 RTX 4070 SUPER 上测得）。

| 速度 | 大致用时 | 适合 |
| --- | --- | --- |
| 普通 | 约 4 分钟 | 任何图片 |
| 快速 | 约 1 分 20 秒 | 照片 |
| 极速 | 约 50 秒 | 照片、试做 |

“快速”和“极速”使用 pi-H3 1.5（Lakonik/pi-H3 和 ComfyUI-piFlow）。插画类图片可能会变得像照片，所以插画请用“普通”生成。
在“快速”和“极速”中，即使提示词很短，应用也会先把它整理成固定格式再使用，以免镜头自行拉近。

如果你之前使用的是 v1.1 或更早版本，首次打开 v1.2 时会更新 ComfyUI（需下载约 6GB；现有约 40GB 的模型会继续使用）。

### 切换界面语言

首次打开时会跟随 Windows 的显示语言。可以在菜单“语言 / Language”中切换为 日本語 / English / 简体中文 / 한국어，切换时会询问是否重新打开应用（如果正在生成视频，则下次打开应用时生效）。在准备窗口中，可以在最上方的下拉框中选择语言。

### 提示词推荐用英文

H3 最擅长按照英文提示词生成内容。用其他语言也能生成，但有时会漏掉内容或变成别的场景。
如果不擅长英文，可以勾选“生成前先将提示词翻译成英文（使用互联网上的免费翻译）”（默认关闭）。勾选后，中文、日文、韩文等非英文文字会被翻译成英文；只用半角 a–z 字母写的行会被视为英文，保持不变。
勾选后，提示词的文字（包括添加到所有提示词末尾的共同文字）会被发送到网上的翻译服务（Google 翻译的免费接口，不可用时使用 MyMemory）。图片不会被发送。不希望被他人看到的内容，请保持关闭并直接用英文书写。

发现翻译错误？欢迎通过 Issue 反馈。

## 한국어

H3 동영상 스튜디오는 이미지가 들어 있는 폴더를 고르고 프롬프트를 쓰기만 하면 MiniMax H3로 **소리가 있는 동영상**을 한꺼번에 만드는 Windows 앱입니다.
모든 작업이 내 PC 안에서 이루어지므로 이용료가 들지 않습니다.

### 필요한 PC

| 항목 | 필요 사양 |
| --- | --- |
| OS | Windows 10 / 11 (64비트) |
| 그래픽 카드 | NVIDIA GeForce RTX 등, VRAM 12GB 이상 (동작 확인: RTX 4070 SUPER 12GB) |
| 메모리 | 64GB 이상 |
| 디스크 여유 공간 | 60GB 이상 (PC 내장 SSD를 권장합니다. 외장 하드디스크에서는 모델을 불러오는 데 시간이 걸립니다) |
| 인터넷 | 처음 준비할 때만 (번역을 사용할 때도 필요) |

### 시작하기

1. [Releases](../../releases)에서 `H3VideoStudio.exe`를 다운로드합니다.
2. 더블 클릭해 실행합니다. "Windows의 PC 보호" 화면이 나오면 "추가 정보" → "실행"을 누르세요 (디지털 서명이 없어서 표시됩니다).
3. 준비 화면에서 설치 위치를 고르고 "PC 확인" → "준비 시작"을 누릅니다. ComfyUI와 H3 모델(약 50GB)을 자동으로 다운로드해 설치합니다. 도중에 멈춰도 다음에 이어서 받을 수 있습니다.
4. 마지막으로 테스트 동영상을 1개 만들어 보고, 정상적으로 만들어지면 준비가 완료됩니다.

### 속도 (보통・빠름・가장 빠름)

"속도"로 만드는 방식을 고를 수 있습니다 (표준 크기, 5초 기준. RTX 4070 SUPER에서 측정한 값).

| 속도 | 소요 시간 | 적합한 용도 |
| --- | --- | --- |
| 보통 | 약 4분 | 어떤 이미지든 |
| 빠름 | 약 1분 20초 | 사진 |
| 가장 빠름 | 약 50초 | 사진, 시험 제작 |

"빠름"과 "가장 빠름"은 pi-H3 1.5(Lakonik/pi-H3 및 ComfyUI-piFlow)를 사용합니다. 일러스트 이미지는 사진처럼 바뀔 수 있으니 일러스트는 "보통"으로 만드세요.
"빠름"과 "가장 빠름"에서는 짧은 문장이라도 카메라가 멋대로 다가가지 않도록, 앱이 문장을 정해진 형식으로 정리한 뒤에 사용합니다.

v1.1 이전부터 사용하던 분은 v1.2를 처음 열 때 ComfyUI를 새로 받습니다(약 6GB 다운로드. 기존 모델 약 40GB는 그대로 사용합니다).

### 화면 언어 바꾸기

처음 열 때는 Windows의 표시 언어를 따릅니다. 메뉴 "언어 / Language"에서 日本語 / English / 简体中文 / 한국어로 바꿀 수 있으며, 바꾸면 앱을 다시 열지 묻는 창이 나옵니다(동영상을 만드는 중이면 다음에 앱을 열 때부터 바뀝니다). 준비 화면에서는 맨 위의 목록에서 고를 수 있습니다.

### 프롬프트는 영어를 권장합니다

H3는 영어로 쓴 내용을 가장 충실하게 만들어 냅니다. 다른 언어로도 만들 수 있지만, 쓴 내용이 빠지거나 다른 장면이 될 때가 있습니다.
영어가 어렵다면 "만들기 전에 프롬프트를 영어로 번역(인터넷 무료 번역을 사용합니다)"에 체크하세요 (처음에는 꺼져 있습니다). 켜면 한국어·일본어·중국어 등 영어가 아닌 문자가 영어로 번역됩니다. 반각 a–z 문자로만 쓴 줄은 영어로 보고 그대로 둡니다.
켜면 프롬프트 문장(모든 프롬프트 끝에 붙이는 공통 문장 포함)이 온라인 번역 서비스(Google 번역 무료 서비스, 사용할 수 없을 때는 MyMemory)로 전송됩니다. 이미지는 전송되지 않습니다. 다른 사람이 보면 안 되는 내용은 끈 상태로 영어로 직접 쓰세요.

번역 오류를 발견하셨나요? Issue로 알려 주세요.
