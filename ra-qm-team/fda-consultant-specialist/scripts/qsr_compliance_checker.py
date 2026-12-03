#!/usr/bin/env python3
"""QSR documentation inventory (21 CFR Part 820).

Reads a project folder of QMS documents and reports, for each Part 820 subsection,
whether a document with a matching file name exists, whether only keyword
mentions exist, or whether nothing was found. It is an evidence inventory, not an
audit: a file name proves a document exists, not that it is adequate.

Note: FDA's Quality Management System Regulation (QMSR) took effect 2 Feb 2026 and
incorporates ISO 13485:2016 by reference. This tool still inventories against the
legacy Part 820 section layout, which maps closely to the ISO 13485 clauses.

Usage:
    python3 qsr_compliance_checker.py <project_dir> [--section 820.30] [--format text|json]

Exit codes: 0 every subsection has a named document, 1 gaps found, 2 unusable input.
"""

import argparse
import re
import sys

from fda_common import (DOC_EXTS, TEXT_DOC_EXTS, InputError, emit, fail, iter_files,
                        name_matches, read_text, resolve_dir, suggested_name, verdict_line)

# QSR sections and requirements
QSR_REQUIREMENTS = {
    "820.20": {
        "title": "Management Responsibility",
        "subsections": {
            "820.20(a)": {
                "title": "Quality Policy",
                "required_evidence": ["quality_policy", "quality_manual", "quality_objectives"],
                "doc_patterns": ["quality_policy*", "quality_manual*", "qms_manual*"],
                "keywords": ["quality policy", "quality objectives", "management commitment"]
            },
            "820.20(b)": {
                "title": "Organization",
                "required_evidence": ["org_chart", "job_descriptions", "authority_matrix"],
                "doc_patterns": ["org_chart*", "organization*", "job_desc*", "authority*"],
                "keywords": ["organizational structure", "responsibility", "authority"]
            },
            "820.20(c)": {
                "title": "Management Review",
                "required_evidence": ["management_review_procedure", "management_review_records"],
                "doc_patterns": ["management_review*", "mgmt_review*", "qmr*"],
                "keywords": ["management review", "review meeting", "quality system effectiveness"]
            }
        }
    },
    "820.30": {
        "title": "Design Controls",
        "subsections": {
            "820.30(a)": {
                "title": "Design and Development Planning",
                "required_evidence": ["design_plan", "development_plan"],
                "doc_patterns": ["design_plan*", "dev_plan*", "development_plan*"],
                "keywords": ["design planning", "development phases", "design milestones"]
            },
            "820.30(b)": {
                "title": "Design Input",
                "required_evidence": ["design_input", "requirements_specification"],
                "doc_patterns": ["design_input*", "requirement*", "srs*", "prs*"],
                "keywords": ["design input", "requirements", "user needs", "intended use"]
            },
            "820.30(c)": {
                "title": "Design Output",
                "required_evidence": ["design_output", "specifications", "drawings"],
                "doc_patterns": ["design_output*", "specification*", "drawing*", "bom*"],
                "keywords": ["design output", "specifications", "acceptance criteria"]
            },
            "820.30(d)": {
                "title": "Design Review",
                "required_evidence": ["design_review_procedure", "design_review_records"],
                "doc_patterns": ["design_review*", "dr_record*", "dr_minutes*"],
                "keywords": ["design review", "review meeting", "design evaluation"]
            },
            "820.30(e)": {
                "title": "Design Verification",
                "required_evidence": ["verification_plan", "verification_results"],
                "doc_patterns": ["verification*", "test_report*", "dv_*"],
                "keywords": ["verification", "testing", "design verification"]
            },
            "820.30(f)": {
                "title": "Design Validation",
                "required_evidence": ["validation_plan", "validation_results"],
                "doc_patterns": ["validation*", "clinical*", "usability*", "val_*"],
                "keywords": ["validation", "user needs", "intended use", "clinical evaluation"]
            },
            "820.30(g)": {
                "title": "Design Transfer",
                "required_evidence": ["transfer_checklist", "transfer_verification"],
                "doc_patterns": ["transfer*", "production_release*"],
                "keywords": ["design transfer", "manufacturing", "production"]
            },
            "820.30(h)": {
                "title": "Design Changes",
                "required_evidence": ["change_control_procedure", "change_records"],
                "doc_patterns": ["change_control*", "ecn*", "eco*", "dcr*"],
                "keywords": ["design change", "change control", "modification"]
            },
            "820.30(i)": {
                "title": "Design History File",
                "required_evidence": ["dhf_index", "dhf"],
                "doc_patterns": ["dhf*", "design_history*"],
                "keywords": ["design history file", "DHF", "design records"]
            }
        }
    },
    "820.40": {
        "title": "Document Controls",
        "subsections": {
            "820.40(a)": {
                "title": "Document Approval and Distribution",
                "required_evidence": ["document_control_procedure"],
                "doc_patterns": ["document_control*", "doc_control*", "sop_document*"],
                "keywords": ["document approval", "document distribution", "controlled documents"]
            },
            "820.40(b)": {
                "title": "Document Changes",
                "required_evidence": ["document_change_procedure", "revision_history"],
                "doc_patterns": ["revision_history*", "document_change*"],
                "keywords": ["document change", "revision", "document modification"]
            }
        }
    },
    "820.50": {
        "title": "Purchasing Controls",
        "subsections": {
            "820.50(a)": {
                "title": "Evaluation of Suppliers",
                "required_evidence": ["supplier_qualification_procedure", "approved_supplier_list"],
                "doc_patterns": ["supplier*", "asl*", "vendor*"],
                "keywords": ["supplier evaluation", "approved supplier", "vendor qualification"]
            },
            "820.50(b)": {
                "title": "Purchasing Data",
                "required_evidence": ["purchasing_procedure", "purchase_order_requirements"],
                "doc_patterns": ["purchas*", "procurement*"],
                "keywords": ["purchasing data", "specifications", "quality requirements"]
            }
        }
    },
    "820.70": {
        "title": "Production and Process Controls",
        "subsections": {
            "820.70(a)": {
                "title": "General Process Controls",
                "required_evidence": ["manufacturing_procedures", "work_instructions"],
                "doc_patterns": ["manufacturing*", "production*", "work_instruction*", "wi_*"],
                "keywords": ["manufacturing process", "production", "process parameters"]
            },
            "820.70(b)": {
                "title": "Production and Process Changes",
                "required_evidence": ["process_change_procedure"],
                "doc_patterns": ["process_change*", "manufacturing_change*"],
                "keywords": ["process change", "production change", "change control"]
            },
            "820.70(c)": {
                "title": "Environmental Control",
                "required_evidence": ["environmental_control_procedure", "monitoring_records"],
                "doc_patterns": ["environmental*", "cleanroom*", "env_monitoring*"],
                "keywords": ["environmental control", "cleanroom", "contamination"]
            },
            "820.70(d)": {
                "title": "Personnel",
                "required_evidence": ["training_procedure", "training_records"],
                "doc_patterns": ["training*", "personnel*", "competency*"],
                "keywords": ["training", "personnel qualification", "competency"]
            },
            "820.70(e)": {
                "title": "Contamination Control",
                "required_evidence": ["contamination_control_procedure"],
                "doc_patterns": ["contamination*", "cleaning*", "hygiene*"],
                "keywords": ["contamination", "cleaning", "hygiene"]
            },
            "820.70(f)": {
                "title": "Buildings",
                "required_evidence": ["facility_requirements"],
                "doc_patterns": ["facility*", "building*"],
                "keywords": ["facility", "buildings", "manufacturing area"]
            },
            "820.70(g)": {
                "title": "Equipment",
                "required_evidence": ["equipment_maintenance_procedure", "maintenance_records"],
                "doc_patterns": ["equipment*", "maintenance*", "preventive_maintenance*"],
                "keywords": ["equipment", "maintenance", "calibration"]
            },
            "820.70(h)": {
                "title": "Manufacturing Material",
                "required_evidence": ["material_handling_procedure"],
                "doc_patterns": ["material*", "handling*", "storage*"],
                "keywords": ["manufacturing material", "handling", "storage"]
            },
            "820.70(i)": {
                "title": "Automated Processes",
                "required_evidence": ["software_validation", "automated_process_validation"],
                "doc_patterns": ["software_val*", "csv*", "automation*"],
                "keywords": ["software validation", "automated", "computer system"]
            }
        }
    },
    "820.72": {
        "title": "Inspection, Measuring, and Test Equipment",
        "subsections": {
            "820.72(a)": {
                "title": "Calibration",
                "required_evidence": ["calibration_procedure", "calibration_records"],
                "doc_patterns": ["calibration*", "cal_*"],
                "keywords": ["calibration", "accuracy", "measurement"]
            },
            "820.72(b)": {
                "title": "Calibration Standards",
                "required_evidence": ["calibration_standards", "traceability_records"],
                "doc_patterns": ["calibration_standard*", "nist*", "traceability*"],
                "keywords": ["calibration standards", "NIST", "traceability"]
            }
        }
    },
    "820.75": {
        "title": "Process Validation",
        "subsections": {
            "820.75(a)": {
                "title": "Process Validation Requirements",
                "required_evidence": ["process_validation_procedure", "validation_protocols"],
                "doc_patterns": ["process_validation*", "pv_*", "validation_protocol*"],
                "keywords": ["process validation", "IQ", "OQ", "PQ"]
            },
            "820.75(b)": {
                "title": "Validation Monitoring",
                "required_evidence": ["validation_monitoring", "revalidation_criteria"],
                "doc_patterns": ["revalidation*", "validation_monitoring*"],
                "keywords": ["monitoring", "revalidation", "process performance"]
            }
        }
    },
    "820.90": {
        "title": "Nonconforming Product",
        "subsections": {
            "820.90(a)": {
                "title": "Nonconforming Product Control",
                "required_evidence": ["ncr_procedure", "nonconforming_records"],
                "doc_patterns": ["ncr*", "nonconform*", "nc_*"],
                "keywords": ["nonconforming", "NCR", "disposition"]
            },
            "820.90(b)": {
                "title": "Nonconformance Review",
                "required_evidence": ["ncr_review_procedure"],
                "doc_patterns": ["ncr_review*", "mrb*"],
                "keywords": ["review", "disposition", "concession"]
            }
        }
    },
    "820.100": {
        "title": "Corrective and Preventive Action",
        "subsections": {
            "820.100(a)": {
                "title": "CAPA Procedure",
                "required_evidence": ["capa_procedure", "capa_records"],
                "doc_patterns": ["capa*", "corrective*", "preventive*"],
                "keywords": ["CAPA", "corrective action", "preventive action", "root cause"]
            }
        }
    },
    "820.120": {
        "title": "Device Labeling",
        "subsections": {
            "820.120": {
                "title": "Labeling Controls",
                "required_evidence": ["labeling_procedure", "label_inspection"],
                "doc_patterns": ["label*", "labeling*"],
                "keywords": ["labeling", "label inspection", "UDI"]
            }
        }
    },
    "820.180": {
        "title": "General Requirements - Records",
        "subsections": {
            "820.180": {
                "title": "Records Requirements",
                "required_evidence": ["records_management_procedure", "retention_schedule"],
                "doc_patterns": ["records_management*", "record_control*", "retention*", "archive*"],
                "keywords": ["records", "retention", "archive", "backup"]
            }
        }
    },
    "820.181": {
        "title": "Device Master Record",
        "subsections": {
            "820.181": {
                "title": "DMR Contents",
                "required_evidence": ["dmr_index", "dmr"],
                "doc_patterns": ["dmr*", "device_master*"],
                "keywords": ["device master record", "DMR", "specifications"]
            }
        }
    },
    "820.184": {
        "title": "Device History Record",
        "subsections": {
            "820.184": {
                "title": "DHR Contents",
                "required_evidence": ["dhr_template", "dhr_records"],
                "doc_patterns": ["dhr*", "device_history*", "batch_record*"],
                "keywords": ["device history record", "DHR", "production record"]
            }
        }
    },
    "820.198": {
        "title": "Complaint Files",
        "subsections": {
            "820.198": {
                "title": "Complaint Handling",
                "required_evidence": ["complaint_procedure", "complaint_records"],
                "doc_patterns": ["complaint*", "customer_feedback*"],
                "keywords": ["complaint", "customer feedback", "MDR"]
            }
        }
    }
}



MIN_KEYWORDS = 2  # distinct keywords in one file before it counts as a mention


def load_corpus(project_dir):
    files = iter_files(project_dir, DOC_EXTS)
    texts = {}
    for rel, p in files:
        if p.suffix.lower() in TEXT_DOC_EXTS:
            t = read_text(p)
            if t is not None:
                texts[rel] = t.lower()
    return files, texts


def assess_subsection(files, texts, sub_id, sub):
    named = [rel for rel, _ in files if name_matches(rel, sub["doc_patterns"])]
    mentions = []
    for rel, text in texts.items():
        hit = [k for k in sub["keywords"] if re.search(r"\b" + re.escape(k.lower()) + r"\b", text)]
        if len(hit) >= MIN_KEYWORDS:
            mentions.append({"file": rel, "keywords": hit})
    status = "documented" if named else ("mention_only" if mentions else "missing")
    return {"subsection": sub_id, "title": sub["title"], "status": status,
            "named_documents": named[:5], "mentions": mentions[:3],
            "expected_evidence": sub["required_evidence"],
            "suggested_file": "qms/" + suggested_name(sub["doc_patterns"][0])}


def finding_for(r):
    if r["status"] == "missing":
        quote = "no file name matches " + ", ".join(r["expected_evidence"]) + " and no file mentions the topic"
        fix = (f"Create {r['suggested_file']} covering {r['title']} "
               f"({' and '.join(r['expected_evidence'])}).")
    else:
        m = r["mentions"][0]
        quote = f"only keyword mentions: {m['file']} ({', '.join(m['keywords'])})"
        fix = (f"Move the content of {m['file']} into a controlled document named "
               f"{r['suggested_file']} so the {r['title']} evidence is findable.")
    return {"subsection": r["subsection"], "title": r["title"], "status": r["status"],
            "evidence": quote, "fix": fix}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Inventory QMS documents against 21 CFR 820 sections.")
    ap.add_argument("project_dir", help="folder holding QMS documents (md, txt, pdf, docx, doc, rst)")
    ap.add_argument("--section", help="one section only, e.g. 820.30")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--detailed", action="store_true", help="list documented subsections too")
    args = ap.parse_args(argv)
    fmt = "json" if args.json else args.format

    try:
        root = resolve_dir(args.project_dir)
        sections = QSR_REQUIREMENTS
        if args.section:
            if args.section not in QSR_REQUIREMENTS:
                raise InputError(f"unknown section {args.section}; choose from {', '.join(QSR_REQUIREMENTS)}")
            sections = {args.section: QSR_REQUIREMENTS[args.section]}
        files, texts = load_corpus(root)
        if not files:
            raise InputError(f"no documents (md, txt, pdf, docx, doc, rst) found under {args.project_dir}")
    except InputError as e:
        return fail(str(e))

    rows = []
    for sid, sdata in sections.items():
        for subid, sub in sdata["subsections"].items():
            r = assess_subsection(files, texts, subid, sub)
            r["section"] = sid
            rows.append(r)
    findings = [finding_for(r) for r in rows if r["status"] != "documented"]
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("documented", "mention_only", "missing")}
    # impact order: missing first, then mention-only; keep document order inside each
    ranked = sorted(findings, key=lambda f: 0 if f["status"] == "missing" else 1)
    actions = [f["fix"] for f in ranked[:3]]

    result = {"project_dir": str(root), "read": {"documents": len(files), "text_documents_searched": len(texts),
              "binary_documents_name_only": len(files) - len(texts)},
              "subsections_checked": len(rows), "counts": counts,
              "note": "File-name and keyword evidence only; not an adequacy review. QMSR (ISO 13485 based) effective 2 Feb 2026.",
              "findings": findings, "next_actions": actions,
              "subsections": rows if args.detailed else None}
    if not args.detailed:
        del result["subsections"]

    lines = [f"QSR documentation inventory: {root}",
             f"Read {len(files)} documents ({len(texts)} searched for keywords, "
             f"{len(files) - len(texts)} pdf/docx/doc matched by file name only).",
             f"{len(rows)} subsections: {counts['documented']} documented, "
             f"{counts['mention_only']} mention-only, {counts['missing']} missing.",
             "Evidence is file names and keywords, not adequacy. QMSR (ISO 13485 based) applies from 2 Feb 2026."]
    if args.detailed:
        for r in rows:
            if r["status"] == "documented":
                lines.append(f"  [OK] {r['subsection']} {r['title']}: {', '.join(r['named_documents'])}")
    for f in ranked:
        tag = "MISSING" if f["status"] == "missing" else "MENTION-ONLY"
        lines += [f"  [{tag}] {f['subsection']} {f['title']}", f"      evidence: {f['evidence']}", f"      fix: {f['fix']}"]
    if actions:
        lines.append("Next actions:")
        lines += [f"  {i}. {a}" for i, a in enumerate(actions, 1)]
    lines.append(verdict_line(len(findings)))
    return emit(result, fmt, lines, len(findings))


if __name__ == "__main__":
    sys.exit(main())
