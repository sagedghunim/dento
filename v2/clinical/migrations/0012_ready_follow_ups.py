# A ready follow-up plan for every procedure (Saged, 2026-11-29). Existing sections get the catalogue's new recipes:
#
# - a procedure that had no standard recipe gets the new one if its recipe is still empty;
# - a procedure that had one (OLD below, frozen as 0006 wrote it) gets the new one only if the clinic never changed
#   it, so a recipe a clinic edited or turned off (an empty one) stays as it is.
# Matched by the catalogue's Arabic name, per clinic (row-level security is forced). Running it again is harmless.

import json

from django.db import migrations

OLD = json.loads('{"علاج عصب قناة واحدة": [{"days": 7, "label": "جلسة عصب تانية", "label_en": "Root canal, 2nd session"}, {"days": 14, "label": "جلسة عصب تالتة", "label_en": "Root canal, 3rd session"}], "علاج عصب قناتين": [{"days": 7, "label": "جلسة عصب تانية", "label_en": "Root canal, 2nd session"}, {"days": 14, "label": "جلسة عصب تالتة", "label_en": "Root canal, 3rd session"}], "علاج عصب ضرس (3 قنوات أو أكثر)": [{"days": 7, "label": "جلسة عصب تانية", "label_en": "Root canal, 2nd session"}, {"days": 14, "label": "جلسة عصب تالتة", "label_en": "Root canal, 3rd session"}], "إعادة علاج عصب": [{"days": 7, "label": "جلسة عصب تانية", "label_en": "Root canal, 2nd session"}, {"days": 14, "label": "جلسة عصب تالتة", "label_en": "Root canal, 3rd session"}], "فتح عصب وتغيير حشو دوائي": [{"days": 7, "label": "استكمال علاج العصب", "label_en": "Continue the root canal"}], "تبييض بالليزر (في العيادة)": [{"days": 2, "label": "متابعة تبييض", "label_en": "Whitening check"}, {"days": 7, "label": "متابعة تبييض", "label_en": "Whitening check"}], "تبييض منزلي بالقوالب": [{"days": 2, "label": "متابعة تبييض", "label_en": "Whitening check"}, {"days": 7, "label": "متابعة تبييض", "label_en": "Whitening check"}], "تقويم معدن (الحالة كاملة)": [{"days": 30, "label": "شد تقويم", "label_en": "Braces adjustment"}], "تقويم شفاف/سيراميك (الحالة كاملة)": [{"days": 30, "label": "شد تقويم", "label_en": "Braces adjustment"}], "شد تقويم شهري": [{"days": 30, "label": "شد تقويم", "label_en": "Braces adjustment"}], "زراعة سنة (غرسة)": [{"days": 7, "label": "متابعة الجرح", "label_en": "Wound check"}, {"days": 90, "label": "تركيب التاج على الزرعة", "label_en": "Implant crown fitting"}], "خلع عادي": [{"days": 7, "label": "متابعة بعد الخلع", "label_en": "Check after the extraction"}], "خلع جراحي": [{"days": 7, "label": "متابعة بعد الخلع", "label_en": "Check after the extraction"}], "خلع ضرس عقل مدفون": [{"days": 7, "label": "متابعة بعد الخلع", "label_en": "Check after the extraction"}], "تنظيف جير وتلميع": [{"days": 180, "label": "تنظيف دوري", "label_en": "Routine cleaning"}]}')


def refresh_recipes(apps, schema_editor):
    from clinics.specialties import SPECIALTIES
    from core.routing import set_clinic_setting

    spec = SPECIALTIES["dental"]
    alias = schema_editor.connection.alias
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = '5s'")  # never queue behind a long read (database review)
        cursor.execute('ALTER TABLE "clinics_clinic" NO FORCE ROW LEVEL SECURITY')
        cursor.execute("SELECT id FROM clinics_clinic ORDER BY id")
        clinics = [row[0] for row in cursor.fetchall()]
        cursor.execute('ALTER TABLE "clinics_clinic" FORCE ROW LEVEL SECURITY')
    for clinic_id in clinics:
        set_clinic_setting(alias, clinic_id)
        with schema_editor.connection.cursor() as cursor:
            cursor.execute("SELECT id FROM clinics_section WHERE clinic_id = %s AND specialty_code = 'dental'", [clinic_id])
            for (section_id,) in cursor.fetchall():
                for p in spec["procedures"]:
                    if not p["follow_up"]:
                        continue
                    before = OLD.get(p["name_ar"], [])
                    cursor.execute(
                        "UPDATE clinical_procedure SET follow_up = %s::jsonb WHERE clinic_id = %s AND section_id = %s "
                        "AND name_ar = %s AND follow_up = %s::jsonb",
                        [json.dumps(p["follow_up"], ensure_ascii=False), clinic_id, section_id, p["name_ar"],
                         json.dumps(before, ensure_ascii=False)])
    set_clinic_setting(alias, None)


class Migration(migrations.Migration):

    dependencies = [
        ('clinical', '0011_split_plans_into_chains'),
    ]

    operations = [
        migrations.RunPython(refresh_recipes, migrations.RunPython.noop),
    ]
