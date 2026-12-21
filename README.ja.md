🌐 [English](./README.md) | [简体中文](./README.zh-CN.md) | **日本語**

# Kurisu 04 ·「Amadeus」牧瀬紅莉栖 AI デスクトップパートナー (`v2.1`)

**Kurisu 04** は、Windows 10/11 デスクトップ上で常駐する『シュタインズ・ゲート（STEINS;GATE）』牧瀬紅莉栖（Amadeus）の Live2D AI デスクトップパートナーです。  
**Electron 35 + Pure WebGL2 Cubism 5.1.0** フロントエンドと **Python FastAPI ローカル連携ゲートウェイ** の 2 プロセス構成を採用し、メインウィンドウは常に**フォーカスを一切奪わない透過クリックスルー（`focusable: false`）**を維持。4 層ローカルベクトル記憶、日本語原声ボイス＋リップシンク、スピーカー環境でも自爆しない Chromium AEC3 全二重音声割り込み、ディスク保存ゼロの画面見守り＆ゲーム伴走、非同期 Web 調査・安全承認付きファイル補助、実験ノートドロワー、軽量 MCP 外部ツールドック、そして 3 言語リアルタイム切替を備えています。

---

## 主な機能（`v2.1`）

1. **4K Cubism 5 Live2D 常駐＆フォーカス非奪取インタラクション**
   - 4K `Kurisu04` Cubism 5 モデルを純粋な WebGL2 パイプラインで描画（表情 10 種・モーション 26 種・30/60 FPS 物理正規化・視線追従）。
   - **`Win32MouseBridge`** によるハードウェア層マウス検知：`WS_EX_NOACTIVATE` を厳守し、作業中のアプリやフルスクリーンゲームを一切邪魔しません。透明部分の完全透過、左ドラッグ移動、頭・鼻・身体タップ、ダブルクリックでチャット入力、カーソル基準最大 `4.5x` ズーム、右ドラッグ視点移動、`Ctrl + ホイール` ウィンドウ拡縮に対応。
2. **5 スロット協調マルチモデル構成**
   - `persona_replyer`（会話と表情・モーション演出）、`visual_mind`（スクショ＆画面タイムライン解析）、`fast_gate`（長文要約＆日本語音声補完）、`tool_planner`（Web/文書/ファイル/MCP ツール・ポモドーロ・ToDo）、`memory_archivist`（バックグラウンド記憶整理）の 5 役を分担。
   - OpenAI 互換 `/v1` および Google Gemini ネイティブ `/v1beta` に対応し、モデル一覧の自動取得や複数プロバイダー混在も可能です。
3. **4 層ローカル長期記憶＋ビジュアル記憶エディタ**
   - SQLite WAL + FTS5 全文検索 + ローカル **Ollama `bge-m3`（1024 次元ベクトル）** + エビングハウス減衰を組み合わせたハイブリッド検索（180 秒アイドル／12 ターンごとの非同期自動整理＋休止・終了時フラッシュ）。
   - 設定センター **Tab 4「記憶・印象」** から個別検索、その場編集（1024 次元ベクトル・FTS5 自動再計算）、冬眠メモリの再活性化、JSON バックアップ入出力が可能。
4. **牧瀬紅莉栖の日本語ボイス常時維持＋3 言語字幕＆リアルタイム口パク**
   - UI 言語に関わらず音声はデフォルトで自然な日本語原声を維持し、WebAudio FIFO キューで `ParamMouthOpenY` を同期（UI が `ja` の場合は無駄のない単一トラック日本語出力、`zh-CN` / `en` は字幕分離デュアルトラック）。
   - **Fish Audio**（紅莉栖向けプリセット 3 種内蔵・任意の `reference_id` 指定可）およびローカル GPU の **GPT-SoVITS** に両対応。
5. **スピーカー対応全二重音声入力（Chromium AEC3）＆即座の割り込み中断**
   - 音声再生とマイク収録を同一 Electron レンダラーで実行し、Chromium 内蔵の **AEC3** エコーキャンセラとバックエンドの意味的エコーガードで、スピーカー再生中の誤反応を防止。
   - **自動全二重** と **プッシュトゥトーク（`Alt + V` 押しながら話す）** を切り替え可能。発話途中で話しかけると `turn_epoch` で即座に発声を停止し、実際に話し終えたセリフだけを記憶へ記録します。エンジンは **Soniox**・**Alibaba Bailian**・**ローカルオフライン（Whisper / SenseVoice 互換）** に対応。
6. **ディスク書き込みゼロの画面見守り＆フルスクリーンゲーム伴走**
   - 64bit Win32 GDI による純メモリ差分キャプチャ＋最大 6 フレーム `2×3` タイムライン結合：**スクリーンショット画像は一切ディスクに保存せずメモリ上で完結**。プライバシー除外ウィンドウやアンチチートの黒・白フレームを自動スキップします。
   - ボーダーレス全画面ゲームを検知すると `[F8] 一緒に遊ぶ / [F9] 少し休む` バーを表示。ゲーム伴走モードでは画面端で透過待機しつつ `bge-m3` を CPU モード（VRAM 0）へ切替、休止モードでは挨拶後に WebGL を停止（`0% GPU`）し、ゲーム終了後に自動で復帰します。
7. **非同期バックグラウンドツール＆`[F8/F9]` 安全承認ガード**
   - `BackgroundTaskRunner` により Web 調査（DuckDuckGo / Tavily / Bocha）、Web・ローカル文書要約（`PDF / MD / TXT / JSON / Log`）、クリップボード整形、システム状態確認、フォルダ整理を裏で実行しつつ、通常会話はブロックしません。
   - 読み取り系は即時実行、ファイル作成や移動を伴う操作は必ず対象パス一覧付きの `[F8] 承認 / [F9] 拒否` 確認バーを経由します（恒久削除コマンドは一切非搭載）。
8. **Amadeus 実験ノート・すりガラスドロワー（`Ctrl + Alt + N`）**
   - 3 タブ構成のサイドドロワー：**実験ノート**（XSS 耐性のある純 DOM Markdown ビューア・全文コピー・編集・`.md` 出力）、**会話履歴**（音声・テキスト・画面・タスクの種別チップ＆`⚡ 割り込み中断` バッジ）、**タスク・タイマー**（バックグラウンド進捗・ポモドーロタイマー・ToDo チェックリスト）。
9. **軽量・安全な MCP 外部ツールドック**
   - 重い依存ゼロの標準 JSON-RPC 2.0 MCP クライアント（`stdio` 黒窓なし子プロセス起動＋秘密環境変数隔離＋終了時プロセスツリー解放 / `http` Streamable HTTP 対応）。
   - 設定センター **Tab 5** に Claude Desktop / Cursor 互換の `mcpServers` JSON 一括貼り付けインポート、接続テスト、サーバー単位の `[F8/F9]` 承認スイッチを搭載。
10. **再起動不要の 3 言語ホットスイッチ＆8 世界線ペルソナ即座切替（`English / 简体中文 / 日本語`）**
    - 初回起動時に OS 言語を自動判定し、タスクトレイ（`🌐 Language / 语言 / 言語`）と設定センター上部バーからいつでも無停止切替。
    - **8 種の牧瀬紅莉栖・世界線ペルソナ**（3 言語計 `24` プリセット：`Amadeus 初期端末`・`Amadeus 電子幽霊`・`深夜のラボ`・`ラボメン004 秋葉原の夏`・`@ちゃんねらー栗悟飯`・`シュタインズ・ゲート 1.048596`・`ヴィクトル研・鬼査読先輩`・`α 0.571024 タイムリープ前夜`）を内蔵し、タスクトレイ `🎭 世界線ペルソナ` からワンクリック切替・短期口調キャッシュ自動リセット・専用登場ボイス＆タッチ反応に対応。

---

## 主なショートカットキー

| ショートカット | 動作 |
| :--- | :--- |
| `Alt + Space`（または紅莉栖をダブルクリック） | チャット入力欄を表示／非表示 |
| `Alt + V` | プッシュトゥトーク（押している間録音、離して送信） |
| `Ctrl + Alt + S` | 範囲指定／全画面スクリーンショット送信 |
| `Ctrl + Alt + N` | Amadeus 実験ノートと履歴ドロワーを開閉 |
| `Ctrl + Alt + K` | **双方向トグル**：紅莉栖を一時休止（`0% GPU`）／デスクトップへ呼び戻す |
| `F8` / `F9` | 頭上に確認バーが出ている間のみ一時的に有効（応答後ただちにキー解放） |

---

## 📦 ワンクリックインストーラー（Python / Node.js 不要・一般ユーザー推奨）

- **最新リリースをダウンロード**：[**`Kurisu04-Setup-v2.1.0-win64.exe`（GitHub Releases）**](https://github.com/SmZ996/kurisu-04/releases/latest)
- Windows 10 / 11（64-bit）対応。Python 3.12 および Electron 35 ランタイムを内蔵しており、インストール後すぐに起動できます。起動後にシステムトレイアイコンを右クリック → **「パートナー設定センター」** から LLM API キーを設定してください（ローカル長期記憶には [Ollama](https://ollama.com/) + `ollama pull bge-m3` を推奨）。

---

## クイックスタート（開発環境）

### 1. 動作要件
- **OS**：Windows 10 / Windows 11（64-bit）
- **Node.js**：20 以上
- **Python**：3.11 〜 3.14
- **任意（長期記憶を使う場合に推奨）**：[Ollama](https://ollama.com/) をインストールし、埋め込みモデルを取得：
  ```powershell
  ollama pull bge-m3
  ```

### 2. Python コアバックエンドのセットアップ
```powershell
cd "services/core"
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
cd ../..

# 任意：サンプル設定をコピー（起動後に「パートナー設定センター」から GUI 設定も可能）
if (-not (Test-Path "config/settings.toml")) {
  Copy-Item "config/settings.example.toml" "config/settings.toml"
}
```

### 3. デスクトップアプリのビルド＆起動
```powershell
cd "apps/desktop"
npm install
npm run build
npm start
```
> Electron がコンソール窓を出さずに Python コアバックエンド（`http://127.0.0.1:18765`）を自動起動・管理します。タスクトレイのアイコンを右クリックすると、言語切替・**パートナー設定センター**・**実験ノート**へすぐアクセスできます。

### 4. 自動テストの実行
```powershell
# Python コアバックエンドテスト
cd "services/core"
.\.venv\Scripts\python.exe -m pytest

# Electron フロントエンドテスト（型チェック・Vitest・Cubism 5 WebGL2 スモーク）
cd "../../apps/desktop"
npm run typecheck
npm test
npm run smoke
```

---

## リポジトリ構成

```text
Makise Kurisu/
├── apps/desktop/          # Electron 35 + WebGL2 Cubism 5.1.0 フロントエンド・5タブ設定・実験ノート
├── services/core/         # Python FastAPI ゲートウェイ・5スロットルーター・4層記憶・TTS/STT・ツール・MCP
├── shared/                # 言語間プロトコル契約 (ws-protocol.schema.json / protocol_constants.json)
├── config/                # settings.example.toml と 24種の3言語・8世界線公式ペルソナ（個人設定は gitignore）
├── assets/model/Kurisu04/ # Live2D Cubism 5 モデル資産とライセンス表記
├── README.md              # English（デフォルト）
├── README.zh-CN.md        # 简体中文ドキュメント
└── README.ja.md           # 日本語ドキュメント（本ファイル）
```

---

## モデルクレジット・非商用利用について（Attribution & Non-Commercial Notice）

- **Live2D モデル資産（`assets/model/Kurisu04/`）**：
  - モデル名：**Kurisu 04**
  - イラスト・モデリング（Illustrator & Rigger）：**[`@linaqruf_`](https://x.com/linaqruf_)**
  - クライアント（Client）：**Astra**
  - 元データセット：[`huggingface.co/datasets/linaqruf/kurisu-04`](https://huggingface.co/datasets/linaqruf/kurisu-04)
  - 詳細は [`assets/model/Kurisu04/LICENSE.md`](./assets/model/Kurisu04/LICENSE.md) をご覧ください。本モデルおよび本プロジェクトは『シュタインズ・ゲート（STEINS;GATE）』（権利元：MAGES. / Nitroplus）の非商用ファン創作・学習目的で制作されており、**商用販売や有料配布は一切禁止されています**。
- **Live2D Cubism SDK**：Live2D Proprietary Software License（非商用無料ライセンス範囲）に準拠しています。
