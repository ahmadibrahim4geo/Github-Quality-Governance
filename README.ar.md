# حوكمة جودة المشاريع على جيت هاب (GQG)

[![CI](https://github.com/ahmadibrahim4geo/Github-Quality-Governance/actions/workflows/ci.yml/badge.svg)](https://github.com/ahmadibrahim4geo/Github-Quality-Governance/actions/workflows/ci.yml)
[![Latest Published Release](https://img.shields.io/github/v/release/ahmadibrahim4geo/Github-Quality-Governance)](https://github.com/ahmadibrahim4geo/Github-Quality-Governance/releases/tag/v1.4.1)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**تحقّق محليًا. ادمج بأمان. سلّم بثقة.**

**الإصدار الحالي:** `1.4.1` | **آخر إصدار منشور متحقق منه:** [v1.4.1](https://github.com/ahmadibrahim4geo/Github-Quality-Governance/releases/tag/v1.4.1) | **الاسم التقني:** `github-quality-governance` | **الترخيص:** [MIT](LICENSE)

**الروابط:** [بوابة التوثيق](docs/index.html) | [English README](README.md) | [الأدلة العربية](docs/ar/index.html)

---

## 1. هوية المشروع ونطاقه

**GitHub Quality Governance (GQG)** مهارة هندسية مستقلة، محايدة للمنصة والنموذج، ومجانية التبعيات الخارجية (Python 3.11+ وGit) لإدارة التكامل المستمر (CI)، والتسليم (CD)، والتحقق المحلي قبل الرفع، وتحديث التوثيق وصفحات الشرح تلقائيًا، وتدقيق أمان GitHub Actions، وتحليل جذور الأعطال، وضمان سلامة الحزم والإصدارات.

## 2. المزايا الرئيسية

- **12 بوابة جودة (`G01`–`G12`)** بسبع حالات صريحة (`PASS`, `FAIL`, `BLOCKED`, `NOT RUN`, `NOT APPLICABLE`, `WARNING`, `PENDING VERIFICATION`) دون تحويل الاختبارات المتخطاة أو المحجوبة إلى نجاح.
- **حوكمة التوثيق وصفحات HTML المشروطة تلقائيًا (`G08`):** مزامنة `README.md` والترجمات دائمًا، وفحص ومزامنة `docs/index.html` والصفحات متعددة المستويات وموارد CSS/JS وروابط `#fragment` وتطابق اللغات عند وجود ملفات HTML أو مولّد مواقع أو GitHub Pages أو إعداد صريح (`html_docs=always`) مع حماية أي `index.html` يشغّل تطبيق ويب، وتجاوز إنشاء HTML بنظافة (`NOT APPLICABLE`) في المشاريع التي لا تحتوي على HTML ولا تتطلبه.
- **نظام طلبات السحب المنظّمة (`Structured PR Workflow` — `G02`, `G09`, `G10`):** يطبّق دورة `Issue -> Branch -> Local Gate -> Evidence-Bound PR -> Remote CI (G10) -> Clean Merge -> Branch Cleanup` عبر أوامر `gqg pr <audit|scaffold|start|verify|create|merge>` مع قوالب GitHub قابلة لإعادة الاستخدام (`templates/github/` بما فيها متغير ثنائي اللغة `--bilingual ar`)، وحراسة ضد الـ PRs الفارغة، وتشغيل جاف افتراضيًا قبل أي تعديل بعيد، والتحقق من نجاح CI على نفس الـ `headRefOid` قبل الدمج مع سجل تنفيذ في `.gqg/execution-log.jsonl`.
- **حوكمة الإصدارات الذكية للإضافات (Plugins) والبرامج التنفيذية (`.exe`) والحزم (`G07`, `G11`–`G12`):** اكتشاف وفحص كل ما يمكن عمل Release له (إضافات Claude/Cursor/Gemini/Kimi/QGIS/VS Code/المتصفحات/WordPress، النسخ المستقلة مثل `gqg-light`، البرامج التنفيذية والمثبّتات `.exe`/`.msi`/`.iss`/`.nsi`/`.wxs`/`.csproj`/Tauri، والحزم والأرشيفات) للتحقق من أحدث إصدار وحداثتها مقارنة بأحدث التعديلات وسلامة الترويسات الثنائية وبصمات `SHA256SUMS` وإنشاء أو تحديث إصدارات GitHub بعد التفويض الصريح (`release inspect`, `release publish`).
- **التحقق المحلي قبل الرفع (`G09`):** فحص اكتمال فهرس Git (`preflight --staged`) والتحقق من الالتزامات الصادرة في نسخة نظيفة معزولة (`preflight`) عبر `scripts/quality-check.py` وخطافات `.githooks/`.
- يتحقق GQG من المهارات الخارجية حسب إصدار المشروع ولغات توثيقه. تتيح نسخة Git المعزولة تشغيل فحص المشروع ومجموعات الاختبارات الفرعية. يعرض تقرير الأمان عينات الاختبار الدفاعية المراجَعة ومدى تغطية الحزم والتنبيهات المؤكدة كلًا على حدة.
- **الحوكمة الذاتية وقياس دقة الفاحص والتخزين المؤقت (`self-check`, `benchmark-accuracy`, `execution-log`):** مرجع تحقق مستقل، وقياس دقة واسترجاع الفاحص على عينة موجبة وسالبة، وتخزين مؤقت للأدلة مرتبط بالبصمة، وسجل تنفيذ دائم قابل للاستئناف تحت `.gqg/`.
- **عقود الأوضاع الـ14 الرسمية وحزم التوافق متعددة المضيفين:** عقد آلي في `modes/contracts.json` (`mode-check`)، وفحص التراخيص وأصل البناء (`license-audit` + `actions/attest-build-provenance`)، وملفات حزم رسمية لـ Codex وClaude Code وCursor وGemini CLI وWindsurf وGitHub Copilot وOpenCode وQwen Code وKimi CLI و`.mcp.json`.
- **تكامل GitHub وخادم MCP (`G10`–`G12`):** مطابقة تشغيلات GitHub Actions على الالتزام الدقيق (`github-check`)، والتحقق من أصول الإصدار وبصماتها، وخادم MCP عبر stdio (`integrations/mcp/gqg_mcp_server.py`) مع وسوم `readOnlyHint` القياسية وفصل أدوات القراءة عن المزامنة المحمية بموافقة صريحة (`confirm=true`).
- **35 ملف تعريف تقني ومعمارية توافق من 6 طبقات:** تدعم Python وJS/TS وGo وRust وC/C++ و.NET وGIS وتطبيقات الويب والمهارات دون احتكار.

## 3. البدء السريع والتحقق المحلي

```bash
# تشغيل الفحوص المحلية الكاملة على مستودع GQG
python scripts/quality-check.py

# اكتشاف مشروع وتقييم البوابات
python scripts/gqg.py discover --repo /path/to/target-repo
python scripts/gqg.py gates --repo /path/to/target-repo --mode "GQG Preflight" --run-tests

# تخطيط ومزامنة وفحص ومعاينة التوثيق والموقع متعدد الصفحات
python scripts/gqg.py docs plan --repo /path/to/target-repo
python scripts/gqg.py docs sync --repo /path/to/target-repo --html-docs if_present
python scripts/gqg.py docs verify --repo /path/to/target-repo
python scripts/gqg.py docs preview --repo /path/to/target-repo --verify-routes

# نظام طلبات السحب المنظّمة (فحص الجاهزية، توليد القوالب، فتح فرع، التحقق، إنشاء ودمج PR)
python scripts/gqg.py pr audit --repo /path/to/target-repo
python scripts/gqg.py pr scaffold --repo /path/to/target-repo --bilingual ar
python scripts/gqg.py pr start --repo /path/to/target-repo --type feat --slug my-change
python scripts/gqg.py pr verify --repo /path/to/target-repo
python scripts/gqg.py pr create --repo /path/to/target-repo --title "feat: my change" --closes 12
python scripts/gqg.py pr merge --repo /path/to/target-repo --pr 12 --wait-ci

# فحص الإضافات والبرامج التنفيذية (.exe) والحزم القابلة للإصدار وتجهيز/نشر الإصدار
python scripts/gqg.py release inspect --repo /path/to/target-repo
python scripts/gqg.py release publish --repo /path/to/target-repo --tag v1.4.1 --authorized

# التحقق المستقل وفحص ما قبل الرفع وعقود الأوضاع والتراخيص
python scripts/gqg.py preflight --repo . --staged
python scripts/gqg.py self-check --repo .
python scripts/gqg.py mode-check --mode "GQG Audit" --action read
python scripts/gqg.py license-audit --repo .
python scripts/gqg.py benchmark-accuracy --repo .

# فحص CI وأصول الإصدار بعد نشره
python scripts/gqg.py github-check --repo . --require-workflow "GQG Self-Governance CI"
python scripts/gqg.py github-check --repo . --verify-published-release v1.4.1
```

## 4. التثبيت في مشروع خارجي

```bash
# التثبيت على مستوى المشروع
python installers/install.py install --platform agents --scope project --project-root /path/to/repo

# التثبيت من الأرشيف المحلي مع التحقق من SHA-256
python installers/install.py install --platform agents --scope project --project-root /path/to/repo \
  --from-zip dist/github-quality-governance-1.4.1.zip --sha256 <SHA256>
```

## 5. الحدود والقيود الصريحة

- تتحقق GQG من نسخة التوثيق المرشحة قبل استبدال الملفات وتحفظ سجل تغيّر الصفحات والحقائق في `.gqg/docs-registry.json`. عند ظهور تعارض، راجع الملف المحدد ثم أعد المزامنة.
- تفحص G04 التقنيات المتجاورة والوحدات المتداخلة كلًا على حدة. إذا انتهى أمر الاختبار دون دليل قابل للقراءة على تنفيذ الاختبارات، تُسجّل الحالة `BLOCKED`.
- خطافات Git المحلية (`.githooks/`) إرشادات حماية محلية ويمكن تجاوزها بـ `--no-verify`؛ الحماية الإلزامية للدمج تتطلب قواعد حماية الفروع على GitHub.
- المنصات التي لم تُشغّل داخل بيئة الاختبار الحالية موثقة في [compatibility/MATRIX.md](compatibility/MATRIX.md) بصفتها `Documented but Untested` أو `Prompt-Only` دون ادعاء تحقق حي.
- فحوص GitHub البعيدة (`G10`–`G12`) تتطلب اتصال شبكة وصلاحية وصول أو `gh` مصادق عليه.

## 6. الترخيص

مرخص بموجب [رخصة MIT](LICENSE).
