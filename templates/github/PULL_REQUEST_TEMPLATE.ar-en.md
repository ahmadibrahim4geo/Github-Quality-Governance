## Summary / ملخص التغيير

<!-- Describe what changed and why / صف ما تم تغييره ولماذا بشكل واضح ومحدد -->

## Linked Issue / المشكلة المرتبطة

<!-- Example / مثال: Closes #123 -->
Closes #

## Local Verification Evidence (GQG) / أدلة التحقق المحلي

- **Branch / الفرع:** `<branch-name>`
- **Head Commit SHA / بصمة الالتزام:** `<commit-sha>`
- **Preflight (`G09`) / فحص ما قبل الرفع:** `PASS`
- **Docs Verify (`G08`) / فحص التوثيق:** `PASS`

| Check / الفحص | Command / الأمر | Status / الحالة |
|---|---|---|
| Local Quality Suite / الفحص المحلي الشامل | `python scripts/quality-check.py` | `PASS` |
| Docs Verification / التحقق من التوثيق | `python scripts/gqg.py docs verify --repo .` | `PASS` |
| PR Verification / التحقق من فرع الـ PR | `python scripts/gqg.py pr verify --repo .` | `PASS` |

## Quality Governance Checklist / قائمة التحقق (GQG)

- [ ] Scope is focused and testable (`G02`) / النطاق محدد وقابل للاختبار
- [ ] Local lint and automated tests pass (`G03`–`G04`) / الفحوص والاختبارات المحلية ناجحة
- [ ] Secret scan and security checks pass (`G05`) / فحص الأسرار والأمان ناجح
- [ ] Documentation and versions are synchronized (`G08`) / التوثيق والإصدارات متزامنة
- [ ] Local preflight passed without `--no-verify` (`G09`) / نجاح فحص ما قبل الرفع دون تجاوز
- [ ] Remote CI (`G10`) must pass before merge / نجاح CI البعيد إلزامي قبل الدمج
