# worldenergydata-lng_terminals

`lng_terminals` domain of the **worldenergydata** namespace, carved out as a uv
workspace member (ADR 0001 Phase 2 — domain-package split, batch 4, #529).

Importable transparently as `worldenergydata.lng_terminals` once the workspace
is installed (`uv sync --all-extras`). Depends on `worldenergydata-core` for
the shared `worldenergydata.common` layer.

## Data relocation (option (i) — data travels with the package)

The curated seed dataset, collector caches, and the optional `lng_terminals.yml`
config override ship INSIDE this member at
`worldenergydata/lng_terminals/_data/` and are resolved package-relative by
`config.py`. The domain is self-contained — no repo-root or external data mount
is required — and the data ships in the built wheel.

## Collector capacity and cache safety

Empty refreshes preserve cached records and success metadata. GIE throughput
requires explicit units and a referenced conversion basis; unknown capacity
remains unset with a warning. See the [capacity basis guide](../../docs/modules/lng/capacity_basis.md)
for the input contract, sources and a worked example.

## Terminal evidence, 21 December 2026

The [review](src/worldenergydata/lng_terminals/_data/curated/terminal_review.csv)
keeps the original name, capacity and status for each of the 227
[seed](src/worldenergydata/lng_terminals/_data/curated/terminals_seed.csv) IDs.
It compares each field with the cited observation before any edit.
It also gives the resulting values and the signed change in million tonnes
per year (MTPA). A missing baseline has no numeric change.

The loader accepts both country names and three-letter codes, so rows
without a capacity still load. It skips the rows whose
`verification_status` is `unverified` and logs their IDs; pass
`TerminalLoader(path, include_unverified=True)` to load them too. A
status other than `verified` or `unverified` rejects the row.

The review is sorted by original capacity, largest first, with missing values
last. Both rows tied at 3.6 MTPA are included in the first 101. All 101
have direct page readings. Of those, 33 capacities agree, 15 differ and
53 comparisons are **not established**. Vopak, for example, describes
Altamira’s import terminal but does not confirm a floating unit.

Across the list, **219 of 227** rows are verified. The review has 222 page
readings and four indexed excerpts. Eight rows remain unverified. These include
Fast LNG Altamira Train 2, whose location is uncertain, and Argentina LNG
Phase 2, whose phase designation is unconfirmed. The CSV retains the search
notes. Each date records when the page or excerpt was read. Older reports
describe conditions at publication. Excerpts, uncertain identities and regional press leads alone
cannot verify fields or trigger edits. Source licences are **not established**.
Only factual observations, references and original notes are recorded.

On 21 December we rechecked all 34 capacity edits against their citations.
Six replace earlier ratings and 28 fill blanks. For 29 rows we read the
source pages directly. For five we checked indexed copies of the cited pages
or tables. These cover Ningbo III, Jaigarh, Jafrabad (ministry table III.9,
row 11), FGEN Batangas and Filipinas LNG Gateway. The review's `access`
and `date_read` describe the original readings.

- Match names by facility identity, including translated names. Read
  `source_name` as the facility in the reference. A related site may appear
  even when the identity comparison is unresolved.
- Compare annual LNG mass directly, including equivalent metric prefixes.
  One Chinese unit of 10,000 tonnes per year equals 0.01 MTPA. Keep tank
  sizes, gas flow, energy, individual phases and terminal totals distinct.
  A lower bound can rule out an old value without supplying a replacement.
- Use the reported stage, including operation evidenced by current service.
  Approvals, commissioning and historical snapshots can differ from the
  current stage. Preserve unresolved seed values. Missing numeric seed cells
  remain empty so readers can parse them. The review spells out
  `not established`.
- The seed citation supports only `verified_fields`. Name alone is insufficient
  for verification. The original cost inventory retains its dated capacity
  and coordinates. The review records independent checks. LNG Canada's two operating trains
  support the status correction there. The dataset remains a sample.
- The loader counts Ras Laffan, Kribi and Singapore once each while the
  seed retains both IDs for each facility. If the primary row lacks a
  capacity, the loader uses the alias's cited capacity and carries over
  its citation for that field. If neither row supplies a capacity, it
  stays unknown. Singapore uses the 11 MTPA peak rating. The annualised
  average is 9 MTPA.

### Follow-up on the 57 unverified rows

| Review stage | Newly verified | Verified out of 227 | Still unverified |
| --- | ---: | ---: | ---: |
| Before follow-up | — | 170 | 57 |
| 20 December | 43 | 213 | 14 |
| 21 December | 7 | 220 | 7 |

The two passes verified **50 of 57** rows. At that point the remaining seven had
empty `verified_fields`. Their notes record the searches and what is
**not established**. A seed value outside `verified_fields` remains a
legacy input. Dates below are UTC and apply to the accompanying links.

#### 21 December 2026

| Facility | What the primary sources establish |
| --- | --- |
| Ace Gas | [Ace Energy Group](https://www.linkedin.com/feed/update/urn:li:activity:7275523148005933059) announced engineering for a planned 3 MTPA unit off Escravos. |
| Calcasieu Pass Train 2 | [EIA, page 2, trains 1–9 and note C](https://www.energy.gov/sites/default/files/2024-02/061%20EIA%2C%202023%20U.S.%20Liquefaction%20Capacity%20Spreadsheet.pdf#page=2) lists trains 1–9 in commercial operation. Note C gives a baseload rating of 0.56 MTPA per train. Replacing the project rating of 10 MTPA lowers the Train 2 entry by 9.44 MTPA. The plant total already includes Train 2. |
| Mina Al-Ahmadi | [EIA, Kuwait natural gas](https://www.eia.gov/international/analysis/country/KWT/) identifies a floating deployment replaced by Al-Zour. The seed changes from onshore to FSRU and from operational to decommissioned. The annual rating remains unverified. |
| Himeji Joint | [Kansai Electric](https://www.kepco.co.jp/corporate/pr/2009/0615-1j.html) describes joint operation with Osaka Gas. Avoid double counting Himeji LNG. |
| Benoa | [Pelindo](https://pelindo.co.id/media/46/dukungan-pemenuhan-energi-bersih-indonesia-pelindo-lakukan-penataan-teerminal-lng-bali-martime-tourism-hub) includes an FSRU in its relocation plan. Service is not established. |
| Filipinas LNG Gateway | [Excelerate’s filing](https://www.sec.gov/Archives/edgar/data/1888447/000114036122012747/ny20000051x11_s1a.htm) names the Batangas Bay project. [DOE Annex A](https://legacy.doe.gov.ph/sites/default/files/pdf/downstream_natgas/NaturalGasDevelopmentPlan.pdf#page=56) supplies the 4.4 MTPA design. The [DOE investment kit](https://doe.gov.ph/sites/default/files/pdf/e_ipo/2024-Energy-Investment-Kit.pdf#page=50) records transfer to Luzon LNG Terminal Inc., replacing AG&P in the seed. |
| Terminal Gás Sul | [New Fortress Energy](https://ir.newfortressenergy.com/news-releases/news-release-details/new-fortress-energy-places-terminal-gas-sul-lng-terminal-santa) reported about 6 MTPA at start-up with Energos Winter. [ANP, row 5](https://www.gov.br/anp/pt-br/assuntos/movimentacao-estocagem-e-comercializacao-de-gas-natural/terminais-de-gas-natural-liquefeito-1/terminais-de-gas-natural-liquefeito) lists no FSRU. Only the historical rating and identity are verified. |

Altamira, BW Singapore and GTA Phase 2 lack a matching floating deployment
or design. Binhai, Dongguan Hongmei, Shenzhen Yingde and Tianjin Nangang
lack a clear match between the named site and operator. See the review
notes for the records searched.

#### 20 December 2026

These 16 annual ratings were blank in the seed. They include project
designs and historical ratings, so their sum would overstate operating
capacity. This pass left previously populated numeric seed fields unchanged.

| Facility | Added MTPA | Basis and source |
| --- | ---: | --- |
| Tianjin (originally CNOOC) | 12 | [NEA, total supply after phase II](https://www.nea.gov.cn/2024-09/13/c_1310786104.htm) |
| Hainan Yangpu | 3 | [PipeChina, existing capacity before phase II](https://www.pipechina.com.cn/front/news/3002218.html) |
| Zhangzhou | 3 | [PipeChina, receiving capacity at start-up](https://www.pipechina.com.cn/front/news/2001824.html) |
| Qingdao | 11 | [Weihai development commission, unloading after tank start-up](https://fgw.weihai.gov.cn/art/2024/1/23/art_66923_4296727.html) |
| Beihai | 3 | [NEA, 2019 design, row 6](https://nfj.nea.gov.cn/file_upload/20200622/64721592808769291_7c49ed9a-3933-4706-b039-2b799956615c.pdf#page=16) |
| Tianjin (Sinopec) | 10.8 | [TEDA, annual unloading](https://www.teda.gov.cn/contents/13/92516.html) |
| Wenzhou | 3 | [Zhejiang Tax Service, phase I design](https://zhejiang.chinatax.gov.cn/art/2025/2/21/art_25757_632783.html) |
| Longkou Nanshan | 5 | [PipeChina, phase I unloading](https://www.pipechina.com.cn/front/news/4926.html) |
| Yantai | 5.9 | [Municipality, design turnover](https://www.yantai.gov.cn/col/col11748/art/2026/art_1b6efb6925604981aafb8ad960ef24f3.html) |
| Ningbo III | 6 | [Municipal port office, expansion design](https://zjjcmspublic.oss-cn-hangzhou-zwynet-d01-a.internet.cloud.zj.gov.cn/jcms_files/jcms1/web3443/site/attach/0/fb7c66b2725241baaa5d54b8662b7425.pdf#page=6) |
| Jaigarh | 4 | [Indian ministry inventory, III.9, row 10](https://www.mopng.gov.in/files/TableManagements/2026-02-25-141451-b06fw-IPNG_Statistics-Report_2024-25.pdf#page=80) |
| Jafrabad | 5 | [PNGRB, section 4.2](https://www.pngrb.gov.in/pdf/press-note/20250407_NG_Projections2030_40.pdf#page=22) |
| FGEN Batangas | 5.26 | [Philippine DOE, table 6, permitted design](https://legacy.doe.gov.ph/sites/default/files/pdf/pep/PEP%202023-2050%20Vol.%20II.pdf#page=25) |
| Nusantara Regas Satu | 3 | [Indonesian ministry, maximum receipt](https://www.migas.esdm.go.id/post/read/FSRU-Jawa-Barat-Resmi-Beroperasi) |
| Lampung | 3 | [Indonesian ministry, FSRU at start-up](https://www.esdm.go.id/assets/media/content/content-pemodelan-dan-prakiraan-penyediaan-dan-pemanfaatan-migas-batubara-ebt-listrik.pdf#page=39) |
| Arun | 3 | [Indonesian ministry, regasification at start-up](https://www.esdm.go.id/assets/media/content/content-pemodelan-dan-prakiraan-penyediaan-dan-pemanfaatan-migas-batubara-ebt-listrik.pdf#page=39) |

Jaigarh uses the ministry's dated inventory at 31 March 2025.
[H-Energy](https://henergy.com/project-jaigarh) describes a commissioned 6 MTPA phase I unit.
The difference and current commercial service are **not established**.

| Facility | Status change | Evidence |
| --- | --- | --- |
| Kribi | Operational → decommissioned | [Golar, Hilli left Cameroon](https://www.sec.gov/Archives/edgar/data/1207179/000117184326007544/exh_991.htm). The vessel survives. This status applies to the deployment. |
| Beihai | Under construction → operational | [NEA, operating record](https://www.nea.gov.cn/20250314/6513b2d161ce4776b43b962aa38abcb4/c.html) |
| Fukuoka | Operational → decommissioned | [Saibu Gas, closure of Fukuhoku Works](https://hd.saibugas.co.jp/ir/stock/meeting/pdf/kabu123_soukai_shoushu.pdf#page=10) |
| Jafrabad | Operational → under construction | [PNGRB, section 4.2](https://www.pngrb.gov.in/pdf/press-note/20250407_NG_Projections2030_40.pdf#page=22) |
| Pecém | Operational → decommissioned | [ANP, operating authorization revoked in July 2024](https://www.gov.br/anp/pt-br/centrais-de-conteudo/publicacoes/boletins-anp/bai/2024/boletim-infraestrutura-2024.pdf) |
| Sepetiba Bay | Planned → operational | [ANP, Karmol Asia supplying four plants](https://www.gov.br/anp/pt-br/assuntos/movimentacao-estocagem-e-comercializacao-de-gas-natural/terminais-de-gas-natural-liquefeito-1/terminais-de-gas-natural-liquefeito) |

| Facility | Operator change | Evidence |
| --- | --- | --- |
| Tianjin (CNOOC), Hainan Yangpu, Zhangzhou | CNOOC → PipeChina | [PipeChina, list of operating terminals](https://www.pipechina.com.cn/front/news/3002218.html) |
| Beihai | Sinopec → PipeChina | [PipeChina, operating portfolio](https://www.pipechina.com.cn/front/news/3002218.html) |
| Wenzhou | ENN Energy → Zheneng | [Zhejiang Tax Service, Xiaomen Island](https://zhejiang.chinatax.gov.cn/art/2025/2/21/art_25757_632783.html) |
| Chita Midorihama | Chubu Electric → Toho Gas | [Toho Gas, city gas plant](https://chita-cool-salmon.tohogas.co.jp/about/) |
| Yokkaichi LNG Center | Cosmo Energy → JERA | [JERA, Yokkaichi sites](https://www.jera.co.jp/static/files/corporate/business/optimization/lng/pdf/20230401lng-yotukaichi.pdf#page=3) |
| Yokkaichi Works | Chubu Electric → Toho Gas | [Toho Gas, facility list](https://www.tohogas.co.jp/corporate/company/institution/lng/pdf/yokkaiti-1.pdf#page=3) |
| Sepetiba Bay | Petrobras → Karpowership Brasil Energia | [ANP, Sepetiba note](https://www.gov.br/anp/pt-br/assuntos/movimentacao-estocagem-e-comercializacao-de-gas-natural/terminais-de-gas-natural-liquefeito-1/terminais-de-gas-natural-liquefeito) |
| Terminal Gás Sul | Petrobras → NFE Power Latam | [ANP, row 5](https://www.gov.br/anp/pt-br/assuntos/movimentacao-estocagem-e-comercializacao-de-gas-natural/terminais-de-gas-natural-liquefeito-1/terminais-de-gas-natural-liquefeito). No FSRU listed. |
| Old Harbour | New Fortress Energy → Excelerate Energy | [Acquisition of the Jamaican operations](https://www.sec.gov/Archives/edgar/data/1888447/000119312525119845/d90474dex991.htm) |

## Comparisons with the cost module

The [comparison](src/worldenergydata/lng_terminals/_data/curated/terminal_cost_comparison.csv)
covers both cost tables. It links 64 seed IDs and identifies 31 cost records
without a seed match. The same project can have separate cost and plant rows.
The comparison lists each link separately and never sums project phases.
Run `python3.12 -m worldenergydata.lng_terminals.cost_comparison` from the
repository root to reproduce the CSV on standard output.

| Facility | Seed MTPA | Cost MTPA | Seed minus cost |
| --- | ---: | ---: | ---: |
| Ras Laffan alias | 77 | 77.1 | −0.1 |
| Freeport | 15.3 | 15 | +0.3 |
| Ichthys | 8.9 | 8.4 | +0.5 |
| PNG LNG | 6.9 | 6.6 | +0.3 |
| Calcasieu Pass | 11.34 | 10 | +1.34 |

Ras Laffan compares with the operating plant inventory. The other four
compare with projects. The comparison leaves 14 links with different scopes
unscored. Yamal’s 17.4 MTPA covers four trains and the 16.5 MTPA project
covers three. Costa Azul’s 3.3 MTPA seed entry is bidirectional and the
3.25 MTPA project covers export phase 1 only. Argentina LNG is also
unscored because the project’s link to Phase 2 is not established.

The comparison treats operating and operational as equivalent. Seven
status labels differ after the edits. The Kribi deployment ended after
the operating inventory's reporting date. Plaquemines is under construction
in the seed and operating in the plant inventory. Golden Pass and Arctic
LNG 2 are under construction in the seed and partially operating in the
project table. GTA phase 1 is operational versus partially operating.
Delfin 1 is planned versus sanctioned. Ksi Lisims is planned versus pre-FID.
