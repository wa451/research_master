# Solの新旧評価比較 2026年12月1日

対象はリポジトリの評価5・6 Full・6 Strict・7・8・9・10。修論の章では順に評価6・2・2・1・3・4・5に対応する。旧修論の数値を保存CSVに照合し、新しい結果は12月1日の正式採点・照合で採用された版を用いた。評価8・10には12月1日に照合された既存採点もある。全28条件、住宅・seed別、run別の数値は[詳細表](sol_stn_boundary_comparison_2026-12-01_tables.md)に収録した。

## 結果の要約

| 評価と主指標 | A 旧正式 | B 旧パターンの参考採点 | C 修正後の正式 | C−A | 比較条件 |
| --- | --- | --- | --- | --- | --- |
| 5 提案の有用非冗長率 | 0.731 ± 0.079 | 10月5日の限定GT修正では一致 | 0.909 ± 0.028 | +0.178 | Arubaの生成・採点期間と指標閾値は共通。状態表、生成、GT、照合が異なる |
| 6 Full F1、提案／LLM-only | 0.784／0.645 | 0.812／0.683 | 0.911／0.677 | +0.127／+0.033 | 同じAruba testのほぼ全域。Aは10カテゴリ、B/Cは9カテゴリ |
| 6 Strict F1、提案／LLM-only | 0.864／0.662 | 0.885／0.718 | 0.528／0.615 | −0.336／−0.047 | 同上。各版内の比較は同一条件・5組 |
| 7 validation F1、各版の最高値 | 0.783 ± 0.068（10, 2） | 0.828 ± 0.056（10, 2） | 0.871 ± 0.048（15, 0） | +0.088 | 28条件・validation期間・選定規則は共通。ラベル方式・入力・LLMが異なる |
| 8 提案F1、低／中／高 | 0.597／0.861／0.939 | 0.613／0.933／0.939 | 0.498／0.767／0.680 | −0.099／−0.095／−0.259 | 14日版の二手法比較から154日版の提案単独分析。頻度窓とADL採点窓も異なる |
| 9 canonical F1、14日・提案／Frequency | 0.066／0.189 | 対応する保存比較なし | 0.211／0.099 | +0.145／−0.090 | 同じ学習窓・test・活動真値。平滑化と前処理実装の変更に伴い代表状態・goldが変化 |
| 10 提案のFRR | 0.125 ± 0.250 | 対応する保存比較なし | 0.257 ± 0.048 | +0.132 | 31日版と14日版。各版内でもFRRの有効run数が4と5 |

Aは境界修正前のGPT-5.6 Sol（Bedrock `us.openai.gpt-5.6-sol`）。Bの主系列は同じ旧出力・旧状態表にH7修正と9カテゴリを適用した既存の `fixed_h7_nine`。Bの評価5だけは10月5日の部分的なWake-up GT改定で、H7・H3の両方を適用した旧154日出力の値は確認できなかった。Cは境界修正後の入力で生成したGPT-6.2 Sol（`us.openai.gpt-6.2-sol`）と対応する採点。Δは未丸めの値から算出した。決定的baselineの単発値、run間の標本標準偏差、評価9のseed間の標本標準偏差を区別する。[旧修論の実験章](../../卒論_修論テンプレート/experiment.tex) · [旧パターン監査](reviewer_c1_h7_h3_audit.md) · [12月1日の正式採点記録](offline_scoring_readiness_2026-12-01.md)

## 何を直接比較できるか

| 対照 | 比較可能な範囲 |
| --- | --- |
| A→B | 同一の旧状態表・旧パターン上で採点の変更を測れる。既存監査の `legacy_h7_legacy10 → fixed_h7_legacy10 → fixed_h7_nine` を使うと、H7のみとADL方式の変更を分けられる。評価6・7、評価8の14日版に対応する。 |
| Cの暦日終端→観測終端 | 同一の新状態表・新パターンで、評価6の末尾109.995166秒の採点方針だけを比較できる。全runの主要指標と出現数は一致。 |
| 各版内の手法比較 | 評価5は同一採点の各baseline、評価6は同じtestの提案対LLM-only、評価9は同じ条件・seed・学習窓のgoldに対する提案対Frequency、評価10 Cは同じsnapshotの提案対Frequencyを比較できる。LLM反復と決定的baselineの反復数は区別する。 |
| A→C、B→C | 条件付きの記述比較。評価7の同じK/hでもLLMと入力が同時に変わる。評価5・6・8・10はK/hも変わり、評価8・10は期間が変わる。評価9は合成センサーイベントと正解活動が同じでも、状態表とcanonical goldが変わる。 |

状態IDは学習した状態表内の識別子である。例えば同名の「状態8」を旧K=10/h=2から新K=15/h=0へコピーしても、センサー構成・対応するベクトル集合・出現の意味は一致する保証がない。Hestiaも両版K=15/h=0だが全72状態表が変わった。旧パターンを新状態表に読み替えた採点、境界だけを切り替えたLLM再実行は実施していない。旧生成時の実送信本文はC1監査で特定できず、保存STNの再現監査を実送信ハッシュの代わりには使えない。[C1・H7・H3の実験記録](../../results/reviewer_c1_h7_h3_audit/final_report.md)

## 評価方法・実験条件の変更

CASAS Arubaはラベル付き `aruba.txt` の同じ220暦日を用いる。生成は注釈を含まない二値センサーイベント、採点は元CASASの活動注釈を使用。センサー34個の個別表現、1秒格子のsample-and-hold、因果的遅延OFF 5秒、学習部分の出現頻度上位K、完全一致優先→閾値内最近傍Hamming→範囲外は「その他」が共通。h=0では完全一致だけを使う。Day 1–14は2010-11-04〜11-17、validation Day 15–154は2010-11-18〜2011-04-06、test Day 155–220は2011-04-07〜2011-06-11。日付指定は開始を含み次日の0時を含まない。共通の4帯はMidnight 00–06、Morning 06–10、Daytime 10–18、Night 18–24。モデルmetadataはBedrock、`us-east-2`、max output 8192、temperature未指定を記録。評価10の新旧準備manifestはtemperature 0.2を記録するが、両版の実行側 `model_metadata.json` は `null`。準備記録と実行記録の差を実験設定の変更とはみなさない。[前処理・境界定義](../architecture/pipeline.md) · [旧実験条件](../../卒論_修論テンプレート/experiment.tex) · [新評価7設定](../../configs/evaluation7_gpt62_sol.json) · [新下流設定](../../configs/downstream_gpt62_sol.json)

| 項目・種類 | AからCへの変更と理由 | 影響範囲 |
| --- | --- | --- |
| LLM・実験条件 | 5.6 Solから6.2 Sol。両手法・全評価に同じモデル版を適用。保存された生成契約・モデルmetadataで確認。モデル単独の寄与を測る同条件生成は未確認 | 全評価のLLM出力。決定的baselineに直接作用しない |
| K/h・選定結果 | Arubaと実宅の下流は旧評価7の10/2から新評価7の15/0へ。評価7は両版ともK 10/15/20/25/30/35/40 × h 0/1/2/3。評価9の**旧採点実績も15/0**で、新設定は新評価7と整合。旧10/2は修正後の準備計画として別に存在する | 5・6・8・10の生成・照合、5・10のbaseline。9の旧正式との差は平滑化と他の世代差 |
| C1 STN境界・実装バグ | 旧共通STNは帯で絞った変化点の隣接を結び、日・帯・gap越しの遷移や滞在を計上し得た。修正後は圧縮前観測範囲、半開区間、carry-in、変化がない日、最終滞在を集計。接した異なる状態のみ遷移、出辺回数から確率、観測のある日数で日平均。構造化入力という評価設計は継続 | 5、6提案、7、8提案、9提案。10は独自の日・帯segmentationで当初からこの共通経路の外 |
| 前処理の同時刻順・実装修正 | 元行順を安定保持、同一時刻・同一センサーの競合は最後の行。固定表の列名順と次元を検証。Arubaの旧状態CSVとの比較可能な29件は、既存の同一条件準備監査でbyte一致。Hestiaの固定入力監査では安定sortでもSTNに追加差 | 共有前処理を使う範囲。旧入力と新入力のK/hや平滑化が違う場合は別の差も入る |
| 直接入力・境界修正と表現変更 | 旧来の帯別状態列から、日・帯・gapで区切りcarry-inを明示した短縮形式へ。日付・時刻・状態の順序を可逆に保持し、`O`/ `C`/ `S`の凡例を明示。日・帯を連結しない入力に揃えた | 6 Full/Strict LLM-only、旧8の比較元。STNを使わない経路も生成入力が変化 |
| プロンプト・生成条件 | Full提案は `pattern_extraction_prompt.md`、Full直接は `direct_log_pattern_extraction_prompt.md`、Strictは `evaluation6_strict_ablation_prompt.md` を新旧で使用。新本文は未確認の居住者属性を削除。「その他」と全OFFの違いと、それぞれの解釈上の制約を明記。直接入力には区間の指示を追加。Wake-upを起床後の行動文脈として指示する点を維持 | 5・6・7・8・9・10の生成。Hestiaは共有の抽出指示を使い、旧workerの「単身高齢者宅」前提を外した |
| パターン抽出・比較設計 | Fullは生活文脈を持つ2–4状態、提案で確率20%以上のedgeを重点化するソフトな指示。LLM-onlyは時刻順状態列。Strictは同じ状態表、共通指示・5キーJSON・2–4状態、入力表現だけを変え、20%制約を置かない。両トラックとも自己遷移主体や機械的反復を避ける。これらの骨格は新旧共通 | 6 Full/Strictの比較範囲。5・7・8・9・10の提案は共有のFull系抽出 |
| 後処理・保存 | Full提案は同一系列を統合し帯別解釈を保持、採点で `sequence × time_band` に展開。Full直接は帯別レコードを保持。Strictは両手法共通で同一帯・系列を正規化・重複除去。新規に元応答と全解釈を別JSONに保存し、採点は互換の統合出力を使う。Hestia・実宅の採点は帯×系列で集合化 | 5・6・7・8・9・10。保存強化と採点上の集約を区別する |
| H7 系列照合・実装バグ | 旧exact照合から、端点が接した有効区間だけを連結し、日・帯・gapを越えない共通matcherへ。境界で区間を切り、帯開始のcarry-inを残す。完全一致と、開始位置が異なる重なり出現を別件とする原則を維持。高速化の再採点は評価7全28条件・140 runで一致 | 5・6・7・8。9と10は独自照合で直接対象外 |
| H3 Wake-up・評価定義 | 旧10ラベルは9通常カテゴリ＋30分proxy。現行の集合F1はSleep、Meal、Relax、Outing、Hygiene、Toileting、Housework、Work、Otherの9カテゴリ。予測・正解双方からWake-upを外す。主睡眠終了は独立の時点診断。正午から翌正午の睡眠日、00–06と重なる主睡眠、60分以内の再入眠を統合、確認できる終点を一対一で照合。新10カテゴリ統合値は未定義 | 6・7・8のADL集合。5は区間GTから旧Wake-up補正を除去。9・10はArubaの定義を使わない |
| 観測終端・採点方針 | 評価6の暦日末2011-06-12 00:00から配布ログ末の2011-06-11 23:58:10.004834を排他的上限とする。最後の109.995166秒は状態保持で、独立した実観測の根拠がない。参考版は暦日末で採点 | 6 Full/Strict。主要値と出現数は全run同一。判定不能Wake-up候補のみ115→114 |
| ADL集合の定義・分母 | 6・7・8は候補の出現に重なるCASAS活動秒を合計し、カテゴリ重なりが合計の10%以上なら正解集合へ。P=共通/予測、R=共通/正解、F1=パターンごとの調和平均を集計。end-to-endは出現なしを0、出現あり・注釈重なりなしを除外。conditionalは出現あり・正解ありのみ。予測欠落・語彙外は有効分母内で0。指標式は共通 | 6・7・8。評価5は別のADL支持指標、評価9はcanonical集合回収、評価10はFRR |
| runと欠損・採点運用 | Arubaの提案・比較対象は各5反復。旧Fullは手法別の欠損除外、旧Strictは完走runの積集合。正式Cは該当する全5 run・全帯の完了が前提。正常な空配列はゼロ出力として完了し、形式不正は正式完了を阻む。run主集計は等重み、評価6の時間帯・ラベル別は行pool。旧方式の欠損ありのFull分母はKI-09に残る | 5・6・7・8、9の正式完了判定。今回6・7の全run完了値に欠損除外の差は入らない。10の空候補FRRは分母未定義 |
| 評価5の期間・baseline | 154日で状態表と生成、Day 1–154をtrain、Day 155–220をtest。旧baselineキャッシュから、修正後の状態系列で抽出し入出力hashを固定したbaselineへ。Frequencyは圧縮train列の2–4状態top 50、Rule-Lはノイズ状態除外、Mは往復・交互も除外、Sは状態反復も除外。FP系は日×帯のtransaction・支持率0.05・top 50、Filteredは構造と滞在時間条件。Transitionはtrain隣接遷移の確率積上位50、長さ2–4・最小確率0 | 5。各baseline 1回。主指標閾値は新旧summaryですべて一致 |
| 評価7の選定・条件維持 | Day 1–14で条件別生成、Day 15–154で選び、testは選定に使わない。選定はend-to-end F1最大、同点はJaccard・exact set match・K・hで安定化。旧10から新9カテゴリに変わるが、この選定規則は同じ | 7、選定を参照する下流のK/h |
| 評価8のscope・頻度集計 | 旧は14日生成の評価6 Full testの正誤を引き継ぎ、頻度を220日状態系列から数え直す。新は154日生成、頻度とADL照合を両方Day 1–154にclipする提案単独分析。own-IDのみを使い物理区間を一意化、IDが重なる場合は同一手法・run内で辞書順最小IDに帰属。三分位は手法×run内で等分、同数は安定ID順。固定帯は同じ6区分 | 8。独立した出現加重集計も保存。空帯は平均F1に加えず、0回帯の出力は0点を含む |
| 評価9の前処理・run | 同じ合成35日暦と6条件×3 seed。Day 29–35を固定test、直前の3/7/14/28日（Day 26–28／22–28／15–28／1–28）を学習。K=15/h=0を実績上維持、平滑化0→5秒、LLM 3→5反復。trainで状態表を学習、testへ固定写像。Frequencyは各条件・seed・窓で1回 | 9。生データと代表状態でのgoldを別々に照合 |
| 評価10のログ・再出現 | 31→14日へ短縮し家電利用条件の差を抑える。暦日70%切捨てで21/10→9/5日。状態表・STN・候補はtrainのみ、testは固定写像。日・帯を独自に分割し、連続2–4状態が同じ帯のtestで1回でも一致するかを判定。Frequencyはtrain支持2以上・帯別top 20。ADL正解なし | 10。分母は各runの帯×系列候補数、空出力はFRR未定義。旧Frequencyは候補保存のみ |

[評価5の算出とbaseline](../evaluations/evaluation_5_adl_correspondence.md) · [評価6の方式](../evaluations/evaluation_6_adl_interpretation_set.md) · [評価7の選定](../evaluations/evaluation_7_parameter_sensitivity_adl_interpretation.md) · [評価8の所有権・頻度仕様](../evaluations/evaluation_8_frequency_stratified_adl_consistency.md) · [評価9の検証仕様](../evaluations/evaluation_9_hestia.md) · [評価10の分割とFRR](../evaluations/evaluation_10_switchbot_holdout.md) · [既知の不一致](known_issues.md) · [プロンプト変更記録](generation_input_revision_2026-11-28.md) · [短縮形式の記録](generation_continuation_compact_2026-11-28.md) · [HestiaとArubaの前処理監査](pre_generation_readiness_2026-10-30.md)

## 評価ごとの変化

### 評価5 有用非冗長率

5 run合計で、異なる系列のrun別件数を足すと60→60、帯別に展開した出力は82→91、評価可能は81→87、有用は59→79（run平均11.8→15.8）。したがって率の向上に加えて、有用候補の絶対数が20件増加した。全5 runで有用件数・率とも上昇。系列長2/3/4の出力数は21/48/13から16/39/36に変化し、4状態候補が増えた。無用は12→8（いずれもADL支持不足、構造的無意味は0）。有用と無用のどちらにも当てはまらない評価可能候補は10→0。旧の分母除外1件はtest出現なし、新4件はtrain出現なし。Cではtrain ADL割当のない3件も支持条件を満たし、分母に含まれて無用に計上される。断片化はAが全runで比較可能対0、Cはrun 5のみ1対で断片0。断片の減少を有用率の増分に帰せない。[評価5の全手法・run別表](sol_stn_boundary_comparison_2026-12-01_tables.md#評価5の手法別集計)

旧のRule-M/Sは0.800で提案0.731より高かった。Cは提案0.909がRule-M/Sの0.789を超えるが、有用絶対数ではTransition 30件に対し提案15.8件。評価5のADL支持はtrainで重なり純度10%以上、最大重なりADLを必ず含み最大3カテゴリ、testで割当集合のhit率またはpurityが0.30以上。文脈なしは構造規則に該当、または非Other ADLのhit率とpurityが両方0.10未満。ADL重なり最小1秒、断片化containment 0.70、分母はtrain/test双方に出る候補のまま。旧GTにはWake-up補正区間493件があった。10月5日の限定GT修正はAの主要値を変えなかったが、現行のWake-up除去、照合、K/h、モデルを独立に比較できる同一出力の保存値は見つからなかった。[旧GT限定修正](wake_up_gt_reassessment_2026-10-05.md) · [旧断片化再集計](evaluation5_reviewer_semantics_2026-10-07.md) · [Cのbaseline manifest](../../results/offline_baselines/evaluation5/aruba_154_15_0/baseline_manifest.json)

### 評価6 Full 提案が伸びた内訳

提案のP/RはAの0.852/0.752からBの0.852/0.793、Cの0.937/0.902へ上昇。A→BのF1差+0.028は同じ出力で確認でき、B→Cでも+0.099が残る。LLM-onlyはA→Bで+0.039、B→Cは−0.006。H7単独で出現数は提案平均15,868.4→15,928.8、LLM-only 790.6→793.2だが、この2手法の旧10カテゴリF1は同じ。Fullの両手法の差はA +0.139、B +0.129、C +0.234で、A/Cとも同番号の全5組で提案が上回る。[旧パターンの再採点](../../results/reviewer_c1_h7_h3_audit/score_summary.csv) · [評価6のP/R/F1・run別表](sol_stn_boundary_comparison_2026-12-01_tables.md#評価6の集計とrun別結果)

提案の出力は52→96件で、平均系列長3.25→2.90。出現ありは45→90件（86.5%→93.8%）。出現あり・正解ありでのconditional F1も0.903→0.972。2・3状態のCは各28・50件すべて出現し、行pool F1は0.982・0.960。MorningはAで15件中7件が出現せずF1 0.378、Cで33件中5件が出現せずF1 0.848。Nightの提案は両版F1 1.000。Cの正解との共通ラベルはMeal 34件、Relax 31件、Work 15件、Sleep 10件。昼・朝の短い系列で出現とラベル一致をともに確保したことが、観測された改善の内訳である。Full直接は78→191件、平均系列長2.97→3.55で、Daytime/Nightは改善、Midnightの行pool F1は0.700→0.200。提案の出現中央値（出現あり）は264→255で、頻度が一様に上がったわけではない。[系列長・帯・ラベルの明細](sol_stn_boundary_comparison_2026-12-01_tables.md#評価6の出力構成)

### 評価6 Strict 短い系列とラベル誤りで逆転

提案はP/RがA 0.948/0.826、B 0.924/0.866、C 0.553/0.520。A→BでF1は+0.022、B→Cで−0.357。LLM-onlyはF1がA→Bで+0.056、B→Cで−0.103。提案−LLM-onlyはAの+0.201 ± 0.089からCの−0.087 ± 0.112へ。Cの同番号差はrun順に−0.006、−0.260、−0.007、−0.021、−0.142で、すべて負。旧10カテゴリを保ったH7単独差は両手法とも0で、正式の観測終端を暦日末にしてもF1は同じだった。[評価6のrun別表](sol_stn_boundary_comparison_2026-12-01_tables.md#評価6の集計とrun別結果) · [観測終端の同一入力比較](../../results/offline_scoring_20261201_eval6_observed/window_sensitivity_by_method.csv)

提案の出力79→204件、帯×系列の5 runを通じた異なり数45→49。旧は2/3/4状態が16/51/12件、Cは全204件が2状態。出現なしは両版2件で、出現合計76,420→187,229、実出現の中央値235→426。conditional F1も0.888→0.533で、再出現してもラベルが合わない。Cの主採点199件のうち、92件で `Other` 単独を予測してすべて0点（Morning 5、Daytime 27、Night 30、Midnight 25）。正解に `Other` は0件。Mealは正解91件のうち共通36、Relaxは90件のうち63、Sleepは正解23件を全て取り逃した。Nightでは頻出する状態1→2（7,600回）や2→1（7,674回）のRelaxは全5 runで正解だが、他の短い系列にはMealやRelax＋Sleepが付き、`Other` との不一致が多い。Midnightの提案・LLM-onlyとも帯内F1が0。CのLLM-onlyは平均3.63状態で、Midnight以外の行pool F1が0.763、0.805、0.954と高く、全体では提案を上回った。[系列長・帯・ラベルの明細](sol_stn_boundary_comparison_2026-12-01_tables.md#評価6の出力構成)

2状態だけでは具体的なADLを表す文脈が不足し、共通指示下で頻出する局所遷移を多数採った可能性がある。ここで確認できるのは「短い出力への集中、実際のADL割当と `Other` 予測の不一致、run間に繰り返し出る候補」の同時発生まで。20%重点化の有無はFullとStrictに元からある差で、同じStrictのA→Cではモデル、代表状態、STN入力、指示文が同時に変わった。予測ADLの `Other` と代表状態ID「その他」は別の量である。[共通Strict指示](../../prompts/evaluation6_strict_ablation_prompt.md) · [Full提案指示](../../prompts/pattern_extraction_prompt.md)

独立のWake-up時点診断では旧パターンBの平均F1がFull提案／LLM-onlyで0.028／0.000、Strictで0.082／0.116。CはFullで0.000／0.036、Strictで両手法0.000（いずれも5 run）。Cのconfirmed起床イベントは各run 65件。集合9カテゴリF1の逆転と別の指標で、起床後文脈を求めた生成指示と主睡眠終点の一致を測る。 [独立イベント定義](wakeup_event_definition.md) · [C Fullのrun別時点診断](../../results/offline_scoring_20261201_eval6_observed/sol/downstream_gpt62_sol_v1/evaluation6_full_observed_usage_verified/wakeup_event_scores.csv) · [C Strictのrun別時点診断](../../results/offline_scoring_20261201_eval6_observed/sol/downstream_gpt62_sol_v1/evaluation6_strict_observed/wakeup_event_scores.csv)

### 評価7 選定条件の逆転

| 条件 | 順位 A→B→C | A F1 | B F1 | C F1 | C−A |
| --- | --- | ---: | ---: | ---: | ---: |
| K=10、h=2 | 1→1→4 | 0.783 | 0.828 | 0.837 | +0.054 |
| K=15、h=0 | 5→5→1 | 0.729 | 0.769 | 0.871 | +0.141 |
| K=15、h=3 | 6→6→2 | 0.705 | 0.761 | 0.849 | +0.144 |
| K=15、h=1 | 8→9→3 | 0.694 | 0.739 | 0.846 | +0.152 |

K=15/h=0のP/Rは0.817/0.689→0.895/0.858、conditional F1は0.788→0.919、平均出力10.8→19.2、平均出現36,906→51,253。K=10/h=2はRecall 0.751→0.835と伸びたが、Precision 0.867→0.860で、conditional F1は0.887→0.877だった。H7単独でスコアが動いたのは28中6条件で最大0.0076。9カテゴリ化後も旧bestの順位は1位、旧のK=15/h=0は5位。CではA比で17条件改善、11条件低下。B比は14条件改善・14条件低下。CでK≤20の12条件はすべてAより上がり、K=35・40の8条件はすべて下がった。Cの1位と2位の差は0.022であり、この5反復での選定結果として記述できる。C1の固定入力監査は旧Solの116 STNすべてに差、人工的出現500→0を確認したが、順位差を単独で説明する再生成対照はない。[28条件の順位・平均・run別](sol_stn_boundary_comparison_2026-12-01_tables.md#評価7の全28条件) · [固定状態表のSTN監査](../../results/reviewer_c1_h7_h3_audit/final_report.md)

### 評価8 14日版と154日版の頻度

旧修論のLow/Middle/Highは**14日生成のFullの2手法比較**で、ADL F1はDay 155–220、層別用出現数は220日分（旧状態系列の先頭・末尾とsummaryを照合）。Cは**154日生成の提案のみ**で、頻度とADL F1の両方をDay 1–154で算出する学習内の診断。2026-12-01採用の同条件14日版と境界修正前Solの154日版の正式値は確認できなかった。旧Bは14日版のまま。旧の提案は52レコード、LLM-onlyは78レコード（主採点71）、新は提案91レコード（主採点88）。5 runのown-ID出現合計は旧提案317,046・旧LLM-only 13,591、新提案183,783。合計は出力集合と窓に依存する。[旧三分位summary](../../archived_results/before_regeneration_2026-11-28/gpt-5.6-sol/8_vs_llm_own_id_fixed/tertile/evaluation8_summary.json) · [頻度範囲・三分位・固定帯とrun別表](sol_stn_boundary_comparison_2026-12-01_tables.md#評価8の三分位固定帯)

例えば提案run 1は、旧0–544／712–3,563／11,793–30,399回、新0–89／90–199／306–3,859回。全runのmin/maxは表に示す通りで、隣の帯と全runで共通の境界を作らない。固定帯では100–999回がA 0.906→C 0.957、1,000–9,999回が0.778→0.494、10,000回以上は両版1.000だがCは5件・4有効run。Cの1,000–9,999回帯では28件中14件が0点で、その全てがHygieneを予測した系列。例えばMorningの状態1→8→1は5 runでHygieneを付け、正解はRelax＋Sleepだった。一方で10,000回以上の5件はRelaxが一致。三分位のCは中0.767、高0.680で単調増加せず、出現加重全体F1も旧提案0.974・新提案0.788。期間・状態表・採点定義が違うため、これらの差は頻度そのものの効果の推定には使えない。[評価8の頻度・分母定義](../evaluations/evaluation_8_frequency_stratified_adl_consistency.md)

### 評価9 Frequencyの変化とgold

旧修論の期間比較は旧 `duration` CSVと一致。実行済みの旧設定はK=15、h=0、平滑化0秒、3 LLM run。後日の準備成果物 `duration_regeneration_20261030_final` にはK=10、h=2・5秒が記録されている。Cの正式入力はrelease `540a66ea7547…` のK=15、h=0・5秒、5 LLM run。どちらも3住宅（compact/corridor/branched）× base/large variability、seed 11/22/33、観測ノイズなし、同じ窓・同じtest。4学習窓すべての `experiment.json` を比較すると研究設定の差は平滑化とLLM反復数。72組すべてでtrain/testを含む `input/sensors.txt`、学習イベント `input/train.txt`、変換後の `analysis/train.csv`、センサー写像、活動区間、target episodeがbyte一致。motifメタデータは生ログ作成記録のhashだけが異なる。状態表・状態系列・promptは72組すべてでbyte差があった。[旧入力のplan](../../output/gpt-5.6-sol/9_hestia/duration/windows/train_14d/experiment.json) · [Cの凍結plan](../../artifacts/hestia_parallel_generation/540a66ea7547b445724261dd3e07f0cb21f13d99eb538ef5974aa743dd0d4fe7/hestia_k15_h0_20261130/inputs/windows/train_14d/experiment.json) · [Hestiaの事前計画](hestia_generation_preparation_2026-11-29.md)

canonical goldの単位は時間帯付き代表状態系列。完了したtrain target episodeを固定状態表へ投影し、同じ帯内に完全に収まる連続2–4状態からepisode支持2以上の候補を作る。target・帯ごとに最大支持、次に最長、同率は全採用。採点は帯付きの一意な系列集合で `P=TP/(TP+FP)`、`R=TP/(TP+FN)`、`F1=2TP/(2TP+FP+FN)`。Frequencyも長さ2–4、同日・同帯・連続・「その他」なし、自己遷移／交互反復除外のtrain出現を数え、2回以上を頻度順・同数はキー順、全帯で上位20。旧新の採点JSONで `metrics.py` のSHA-256は同一。 `evaluation.py` のhash差はbaseline検証・読込元や診断出力先などにあり、旧コードとの照合で選択式・primaryの採点式は共通。P/Rの片方が分母0ならその値はN/A、両集合空ならF1もN/A。候補を同一seed内のLLM反復で平均し、overallではseed内6条件も等重み、3 seedで平均・標本標準偏差を報告。旧集計は欠落・不正反復のあるseedを主集計から除外し、正式Cは全反復の完了を要求する。旧54→新90 LLM run/窓、Frequencyは新旧18/窓、全件完了だった。[Hestiaのgold・採点コード](../../Hestia/src/smart_home_sim/experiments/metrics.py) · [Frequencyと入出力検証](../../Hestia/src/smart_home_sim/experiments/evaluation.py) · [学習窓・住宅・seed・run別表](sol_stn_boundary_comparison_2026-12-01_tables.md#評価9の学習窓別結果)

| 学習窓 | 提案 F1 A→C | Frequency F1 A→C | 提案−Frequency A→C | gold数 A→C |
| --- | --- | --- | --- | --- |
| 3日 | 0.039→0.227 | 0.148→0.104 | −0.109→+0.124 | 12.17→36.06 |
| 7日 | 0.068→0.221 | 0.175→0.099 | −0.108→+0.122 | 13.44→35.94 |
| 14日 | 0.066→0.211 | 0.189→0.099 | −0.122→+0.113 | 15.44→35.94 |
| 28日 | 0.066→0.224 | 0.226→0.103 | −0.160→+0.121 | 15.61→36.11 |

Frequencyは候補数20を維持し、3日ではTPが2.50→2.89でPrecisionが0.125→0.144と改善した一方、gold約3倍でRecallが0.205→0.081、F1が低下。28日はTPも4.00→2.83に落ちている。14日のFrequency候補360件中の2状態系列は128→174件。どの系列が上位になるかと、何をgoldとして数えるかが両方変わった。例えば3日branched/base seed 11は、FrequencyのTP/FPが3/17で同じでもgold17→40、FN14→37、F1 0.162→0.100。Cの7日と14日でFrequency F1が同じなのは、18条件のTP/FP/FNが一致するためで、帯×系列の候補集合が完全一致するのは16/18条件だった。[旧duration集計](../../archived_results/before_regeneration_2026-11-28/gpt-5.6-sol/9_hestia/duration/evaluation9_duration_summary_runs.csv) · [Cの両手法の採点](../../results/gpt-6.2-sol/evaluation9_offline/540a66ea7547b445724261dd3e07f0cb21f13d99eb538ef5974aa743dd0d4fe7/both_verified/evaluation9_duration_summary_runs.csv)

提案は14日で出力平均12.35→12.61と小幅な増加に対し、TP 0.93→5.13、Precision 0.077→0.414、Recall 0.060→0.145。Cでは全学習窓・全6住宅条件の平均でFrequencyを超えた。旧は14日のcorridor/baseだけがFrequencyを超えた。14日でtrainの状態「その他」時間比率は0.507→0.750、提案のtest活動被覆率は0.190→0.776、ADL macro-F1は逆に0.195→0.097。見える状態の組み合わせと活動区間内の回収は後者の意味ラベル評価と別の量である。決定的なFrequencyまで動いた事実と同じ `metrics.py` は、変化をLLMだけやF1算出式の変更に帰せない根拠になる。平滑化と同時刻処理は入力側、共通STNのC1は主にLLM入力側の変更である。前処理要因の寄与率、あるいは同じgoldを固定したLLMの寄与は保存比較から確定できない。[被覆・断片・Otherの詳細表](sol_stn_boundary_comparison_2026-12-01_tables.md#評価9の学習窓別結果) · [Hestiaの固定条件STN監査](pre_generation_readiness_2026-10-30.md)

### 評価10 ログ期間・再出現分母

旧は2026-08-19〜09-19の31日（train 08-19〜09-09、test 09-09〜09-19）、新は旧snapshotを切り出した08-19〜09-02の14日（train 08-19〜08-28、test 08-28〜09-02）。すべてAsia/Tokyoの半開範囲。test自体の日付が入れ替わった。旧のイベント3,127件（train 1,843、test 1,284）から新1,168件（802、366）。5センサーの写像、各日×4帯の分割、1秒・平滑化5秒は共通で、K/hと生成モデル・指示文は変化。家電記録は操作の記録であり、新期間の学習側とtest側の実稼働が等しい根拠はない。[旧snapshot・分割manifest](../../archived_results/before_regeneration_2026-11-28/gpt-5.6-sol/10_real_home_temporal_generalization/2026-08-19_2026-09-19/evaluation10_manifest.json) · [14日条件の記録](../evaluations/evaluation_10_switchbot_holdout.md#2026-11-29-新しい14日版の正式評価条件未実行)

提案の候補総数は5→23、再出現候補は1→6、test出現数はrun合計4→36。旧は `N/A, 0/1, 0/1, 0/1, 1/2` の4有効runでFRR 0.125、新は `1/4, 2/6, 1/4, 1/5, 1/4` の5有効runで0.257。候補を全runでpoolした1/5・6/23とは集計が異なる。旧の再出現はrun 5のMidnightだけ。新は同じMidnight系列が全5 runで各4回、run 2にMorning系列20回が加わる。合計6件の単位は帯×系列×runで、Midnightの同一候補を5反復で数えている。Frequencyは旧準備に80候補が保存されていたが、旧正式CSVにFrequencyの採点なし。Cでは49/75（0.653）、日単位再現率0.363。提案の日単位再現率は0.050→0.205だが、これは候補別に出現したtest日数を10日または5日で割る補助指標である。[run別分母・分子](sol_stn_boundary_comparison_2026-12-01_tables.md#評価10のrun別再出現と分母) · [旧Frequency候補](../../output/gpt-5.6-sol/10_real_home_temporal_generalization/2026-08-19_2026-09-19/frequency_patterns.json)

## 修士論文で使える考察

1. **構造化入力の利点はFullとStrictで分けて述べる。** 新FullのSolでは出現とADL付与の両面が改善し、LLM-onlyに対する優位が拡大した。新Strictでは出現頻度の高い局所遷移を多く採ったが、ADLの `Other` が多数を占め優劣が逆転した。旧修論の「両トラックでSolのF1が改善」という主張は新正式値へ引き継げない。
2. **評価7の選定は特定のモデル・表現とvalidationに結び付ける。** 同一旧出力のH7・H3再採点だけでは選定は変わらなかった。K=15/h=0は新しい入力・モデル・ADL採点での選定値であり、手法一般の最適設定や独立test成績へ読み替えない。
3. **評価5は率と件数、評価8は頻度と意味整合性を併記する。** 有用率、有用件数、全出力件数がいずれも増えた。Transitionにはなお有用件数で差がある。154日版の頻度分析では中位が高位を上回るため、旧修論の単調な傾向は旧14日版の記述に限る。
4. **評価9は正解系列が表現に依存する。** 生の正解活動が同じでも、平滑化と固定写像後のgoldが変わり、FrequencyのRecallが低下した。新条件でのcanonical系列回収の優位、test活動被覆の上昇、意味ADL macro-F1の低下は並記できる。
5. **評価10は期間別の将来再現性として報告する。** 新14日版で候補数・再出現候補数・FRRが増え、同期間のFrequencyがFRRで上回った。実宅のADL精度や住人・季節一般への外挿には活動正解と追加の観測条件が必要である。

## 保存先と証跡

旧 `results/gpt-5.6-sol/` の元パスは11月28日退避前のmanifestに残る。表のAは移動済みアーカイブを参照した。選んだ旧snapshotの集計・run別CSV 9ファイルは、アーカイブとsnapshotの両方でmanifest SHA-256に一致した。評価5だけはsnapshotにある `individual_fixed` の後に、旧修論が引用した `reviewer_fixed` をAとして採用した。10月5日の旧Wake-up GT再評価と10月29日のH7/H3監査は別成果物である。[旧snapshot manifest](../../results/final_evaluation_snapshot/gpt-5.6-sol/snapshot_manifest.json) · [10月7日保存値照合](saved_statistics_2026-10-07.md)

| 評価 | A 旧正式・修論参照値 | B 旧出力の参考 | C 新正式 |
| --- | --- | --- | --- |
| 5 | [旧査読対応版](../../archived_results/before_regeneration_2026-11-28/gpt-5.6-sol/5_pattern_quality_reviewer_fixed/) | [10月5日の部分再採点](../../results/wake_up_gt_reassessment_20261005/gpt-5.6-sol/eval5/) | [154日・7 baseline](../../results/gpt-6.2-sol/downstream_gpt62_sol_v1/ecb939dd6354e17a55866c8b4271e9f0dbcd6c1f9dc6de8032659a0934da128a/evaluation5_154days_offline/) |
| 6 Full | [旧Full test](../../archived_results/before_regeneration_2026-11-28/gpt-5.6-sol/6_adl_match_individual_holdout_test_direct_time_split/) | [監査run別CSV](../../results/reviewer_c1_h7_h3_audit/scores_by_run.csv) | [観測終端・使用量照合版](../../results/offline_scoring_20261201_eval6_observed/sol/downstream_gpt62_sol_v1/evaluation6_full_observed_usage_verified/) |
| 6 Strict | [旧Strictとmanifest](../../archived_results/before_regeneration_2026-11-28/gpt-5.6-sol/6_strict_ablation/aruba_individual_10_2_14days_holdout_test/) | [監査run別CSV](../../results/reviewer_c1_h7_h3_audit/scores_by_run.csv) | [観測終端版](../../results/offline_scoring_20261201_eval6_observed/sol/downstream_gpt62_sol_v1/evaluation6_strict_observed/) |
| 7 | [旧検索・選定manifest](../../archived_results/before_regeneration_2026-11-28/gpt-5.6-sol/7_param_search_14d_5runs_individual_holdout/) | [旧出力の順位比較](../../results/reviewer_c1_h7_h3_audit/eval7_rank_comparison.csv) | [12月1日照合結果・選定manifest](../../results/offline_scoring_20261201_audited/sol/evaluation7_gpt62_sol_v1/evaluation7_final/) |
| 8 | [14日Full由来の三分位・固定帯](../../archived_results/before_regeneration_2026-11-28/gpt-5.6-sol/8_vs_llm_own_id_fixed/) | [14日頻度の感度CSV](../../results/reviewer_c1_h7_h3_audit/evaluation8_frequency_sensitivity.csv) | [154日提案のみ・三分位と固定帯](../../results/offline_scoring_20261201_audited/sol/downstream_gpt62_sol_v1/ecb939dd6354e17a55866c8b4271e9f0dbcd6c1f9dc6de8032659a0934da128a/evaluation8_154days/) |
| 9 | [旧duration・3 run/seed](../../archived_results/before_regeneration_2026-11-28/gpt-5.6-sol/9_hestia/duration/) | 該当なし | [正式2手法・both_verified](../../results/gpt-6.2-sol/evaluation9_offline/540a66ea7547b445724261dd3e07f0cb21f13d99eb538ef5974aa743dd0d4fe7/both_verified/) |
| 10 | [31日・LLMのみ正式採点](../../archived_results/before_regeneration_2026-11-28/gpt-5.6-sol/10_real_home_temporal_generalization/2026-08-19_2026-09-19/) | 該当なし | [14日・2手法正式結果](../../results/gpt-6.2-sol/10_real_home_temporal_generalization/2026-08-19_2026-09-02/60c028edc4452f12f51d9f499b560260820373426b800f86ffa6f1f66d60a594/offline_scoring/) · [12月1日照合](../../results/offline_scoring_20261201_audited/sol/downstream_gpt62_sol_v1/60c028edc4452f12f51d9f499b560260820373426b800f86ffa6f1f66d60a594/evaluation10/) |

評価6の `calendar-reference` は**新**パターンに対する終端感度で、Bには含まない。評価9の `both_verified` は432行の採点コードhashが一致する版。先行の `both` と提案単体の監査出力を主表に混ぜていない。11月の生成・準備記録と12月1日の採点・照合記録は日付を区別した。今回の調査は保存済みCSVの記述集計、manifest・ソースの読取りと照合、Markdown作成のみを行った。評価6・7の正式完了記録と評価8のsummaryが列挙する出力34件をSHA-256で照合し、Hestia新旧720行のTP/FP/FN・抽出数・gold数・F1の整合を検査した。[12月1日の作業記録](offline_scoring_readiness_2026-12-01.md)
