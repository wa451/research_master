# 修論の関連研究追加（2026-10-24）

対象は[第2章](../../卒論_修論テンプレート/research.tex)、[参考文献](../../卒論_修論テンプレート/bib/my.bib)、両箇条書き版の同じ章。既存11件に8件を追加し、計19件とした。関連研究としての比較であり、新たな比較実験を行ったという意味ではない。

## 採用文献・概要・理由

| 追加文献 | 概要 | 追加した理由・本文の位置 |
| --- | --- | --- |
| Peiほか（2001）, **PrefixSpan: Mining Sequential Patterns Efficiently by Prefix-Projected Pattern Growth**。[原著](https://hanj.cs.illinois.edu/pdf/span01.pdf)・[DOI](https://doi.org/10.1109/ICDE.2001.914830) | 接頭辞ごとに探索対象を射影し、頻出部分系列を探索する。 | 第2.1節。逐次探索の代表的手法を補い、本稿の連続部分系列の出現回数と、一般の部分系列・支持度を区別する。 |
| Rashidiほか（2011）, **Discovering Activities to Recognize and Track in a Smart Environment**。[原著](https://pmc.ncbi.nlm.nih.gov/articles/PMC3100559/)・[DOI](https://doi.org/10.1109/TKDE.2010.148) | センサ列の反復を発見・クラスタリングし、活動を認識・追跡するADMを提案する。 | 第2.2節。分類済み活動を前提としない活動発見という、本研究に直接つながる系譜を補う。教師なしの候補発見自体を新規性としない。 |
| Thukralほか（2025）, **Layout-Agnostic Human Activity Recognition in Smart Homes through Textual Descriptions Of Sensor Triggers (TDOST)**。[著者公開原稿](https://arxiv.org/html/2405.12368v1)・[正式版DOI](https://doi.org/10.1145/3712278) | センサの場所・種類などを文章化し、埋め込みを使う認識モデルを住宅間で転用する。 | 新設の第2.3節。意味情報を含む入力表現の先行研究として追加。元の住宅での教師あり学習と、移転先で再学習しないことを区別する。 |
| Fioriほか（2026）, **GNN-XAR: A Graph Neural Network for Explainable Activity Recognition in Smart Homes**。[正式版本文](https://civitarese.di.unimi.it/publications/24-mobiquitous.pdf)・[出版社](https://link.springer.com/chapter/10.1007/978-3-032-10554-7_19) | 窓内のイベント・活性状態をグラフ化し、GNNによる活動分類と重要なノード・エッジに基づく説明を行う。 | 新設の第2.3節。グラフ利用・説明生成の近接研究を補い、窓内グラフと長期の代表状態遷移を集約するSTNの違いを明示する。 |
| Huaほか（2019）, **rIoT: Enabling Seamless Context-Aware Automation in the Internet of Things**。[著者公開原稿](https://arxiv.org/pdf/1911.01281)・[正式版DOI](https://doi.org/10.1109/MASS.2019.00035) | 文脈の類似性と適応的な分割を用い、やり取りから利用者の選好を学んで機器との相互作用を個人化する。 | 第2.4節。既存の文献追加TODOを解消し、履歴の解釈と機器の選択・操作の個人化を区別する。 |
| Civitareseほか（2025）, **Large Language Models Are Zero-Shot Recognizers for Activities of Daily Living**。[著者公開原稿](https://arxiv.org/html/2407.01238v3)・[正式版DOI](https://doi.org/10.1145/3725856) | 固定時間窓のセンサ観測を文章化し、LLMで一つのADLを推定するADL-LLMを提案する。 | 第2.5節。環境センサからLLMでADLを推定する直接的な先行研究。本稿の候補選択＋ADL集合付与と、窓ごとの活動分類の評価単位を区別する。 |
| Fioriほか（2026）, **Improving Zero-shot ADL Recognition with Large Language Models through Event-based Context**。[大学の正式版記録・概要](https://air.unimi.it/handle/2434/1270035)・[DOI](https://doi.org/10.1109/DCOSS-IoT69657.2026.00035) | イベントに基づく分割で、LLMへ与える文脈を構成し、zero-shot ADL認識を検討する。 | 第2.5節。入力の文脈構成に焦点を当てた近年の研究を補い、本研究のSTN入力比較を位置付ける。 |
| Fioriほか（2025）, **Leveraging Large Language Models for Explainable Activity Recognition in Smart Homes: A Critical Evaluation**。[著者公開原稿](https://arxiv.org/html/2503.16622v2)・[正式版DOI](https://doi.org/10.1145/3766900) | LLMe2e・LLMExplainerによる説明生成を検討し、利用者評価と、観測に裏付けられない説明への過信を論じる。 | 第2.5節。ADL集合の整合性、説明の理解しやすさ、観測への忠実性を分ける根拠を補う。 |

## 出典の確認と版の区別

- 内容は出版社・著者公開本文・所属大学の公開記録を確認した。書誌は出版社登録のCrossrefメタデータおよび原著・大学記録と照合した。検索結果の解説サイトを論文内容の根拠にはしていない。
- PrefixSpanは7著者・215–224頁の2001年ICDE版を採用し、2004年の拡張版と区別した。原著の定義・接頭辞射影を確認し、古い追加TODOを削除した。
- ADMは原著の活動発見・クラスタリング・multi-HMMによる追跡を確認した。活動発見を無条件に既知ADL名の自動獲得とみなす説明はしていない。
- TDOSTは2024年公開原稿の第3節で処理・学習条件を確認し、正式掲載版の2025年・IMWUT 9(1)・1–38頁・DOIを採用した。
- GNN-XARは正式版本文の第3節・実験設定を確認した。会議名のMobiQuitous 2024、2025年のプレプリント公開、正式掲載年の2026年を区別し、書誌年は出版社に合わせた。
- rIoTは2019年MASS版・227–235頁を採用した。arXivの2020年改訂日を正式掲載年としていない。旧Project資料との同一性を主張せず、今回確認した原著に基づいて採用した。
- ADL-LLMは公開原稿の第3節、説明生成研究は第3節・第4.3.2節・第5節を確認した。説明生成研究の利用者調査は正しく分類された例を対象とするため、高評価を誤分類時も含めた忠実性の保証とはしていない。
- イベント文脈研究の正式版はDCOSS-IoT 2026・223–227頁で、題名に **and Confidence** はない。正式版の本文は今回取得しておらず、追記は大学の公開概要で確認できるイベント分割・活動認識の範囲に限定した。[長い公開原稿](https://arxiv.org/html/2601.08241v1)の信頼度推定や性能数値を、正式会議版の結果として転載していない。会議開催月と大学登録の公開月には違いがあるが、採用書誌では一致する年を使う。

## 反映・確認結果

- 文章版と両箇条書き版の関連研究へ反映。追加・更新した本文は既存の`RevisionText`で緑字にし、前回のRQ修正の緑字は保持した。
- 箇条書き版へ16項目、推敲版へ対応するR489–R504を追加。既存コメント番号を維持し、計496項目・496コメントとした。追記により古くなったR046・R050・R060のコメントと、冒頭の色・番号の案内も更新した。
- 新しい「センサ情報の言語表現・グラフ表現」節を設け、章末でLLM-onlyが既存ADL認識法の再実装ではないことを明示した。
- pLaTeX・pBibTeX・dvipdfmxで3版をビルド。文章版65ページ、箇条書き版68ページ、推敲版93ページ。各版の参考文献は19件。
- 目次・第2章・参考文献等、3版計39ページを描画して目視確認し、文字の欠け・重なりなし。追加した16コメントも本文直下の同じページに配置されている。
- 未定義引用・未解決参照・重複引用キー・BibTeXエラー・Overfull hbox/vboxなし。元からの`caption`警告、文章版のUnderfull hbox通知2件は残る。
- 両箇条書き版の第2章本文一致、既存11件の書誌保持、第2章以外の本文・図表・評価数値が不変であることを確認。研究コード、プロンプト、データ、保存済み評価結果は編集せず、再生成・再採点・APIによる実験は行っていない。

STNの境界処理・生成時入力の証跡・説明品質の未評価など、本文にある既存の未解決事項は残る。今回の引用追加は、それらを解決したことや、既存システムに対する性能上の優越性を示すものではない。
