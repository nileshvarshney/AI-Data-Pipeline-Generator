from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import SourceColumn, SourceConnection, SourceProfile, SourceTable, TableRelationship


@dataclass(slots=True)
class SchemaInferenceResult:
    table_count: int
    candidate_primary_keys: int
    candidate_foreign_keys: int
    relationships_created: int


class SchemaIntelligenceService:
    def infer_for_connection(
        self,
        db: Session,
        *,
        connection: SourceConnection,
    ) -> SchemaInferenceResult:
        tables = db.scalars(
            select(SourceTable).where(SourceTable.source_connection_id == connection.id)
        ).all()
        if not tables:
            return SchemaInferenceResult(0, 0, 0, 0)

        columns = db.scalars(
            select(SourceColumn)
            .where(SourceColumn.source_connection_id == connection.id)
            .order_by(SourceColumn.source_table_id.asc(), SourceColumn.ordinal_position.asc().nulls_last())
        ).all()
        columns_by_table: dict[UUID, list[SourceColumn]] = {table.id: [] for table in tables}
        for column in columns:
            columns_by_table.setdefault(column.source_table_id, []).append(column)

        profiles = db.scalars(
            select(SourceProfile).where(SourceProfile.source_connection_id == connection.id)
        ).all()
        profile_by_table_id = {profile.source_table_id: profile for profile in profiles}

        pk_candidates_by_table: dict[UUID, list[dict[str, Any]]] = {}
        candidate_pk_count = 0
        for table in tables:
            profile = profile_by_table_id.get(table.id)
            profile_data = profile.profile_json if profile and isinstance(profile.profile_json, dict) else {}
            row_count = self._to_int(profile_data.get("row_count")) or table.row_count or 0
            distinct_counts = profile_data.get("distinct_counts") if isinstance(profile_data.get("distinct_counts"), dict) else {}
            null_percentages = profile_data.get("null_percentages") if isinstance(profile_data.get("null_percentages"), dict) else {}

            candidates: list[dict[str, Any]] = []
            for column in columns_by_table.get(table.id, []):
                score = 0.0
                reasons: list[str] = []
                cname = column.name.lower()
                tname = table.name.lower()
                tname_singular = tname[:-1] if tname.endswith("s") else tname

                if cname in {"id", f"{tname}_id", f"{tname_singular}_id"}:
                    score += 0.45
                    reasons.append("column_name_matches_id_pattern")

                family = self._type_family(column.data_type)
                if family in {"integer", "uuid", "string"} and cname.endswith("id"):
                    score += 0.05
                    reasons.append("identifier_compatible_datatype")

                distinct_value = self._to_int(distinct_counts.get(column.name))
                if row_count > 0 and distinct_value is not None and distinct_value == row_count:
                    score += 0.35
                    reasons.append("distinct_count_matches_row_count")

                null_value = self._to_float(null_percentages.get(column.name))
                if (null_value is not None and null_value <= 0.0) or not column.is_nullable:
                    score += 0.15
                    reasons.append("column_is_non_nullable")

                if score >= 0.55:
                    rounded = round(min(score, 1.0), 4)
                    candidates.append({"column": column.name, "score": rounded, "reasons": reasons})

                column_metadata = dict(column.metadata_json or {})
                column_metadata["primary_key_candidate_score"] = round(min(score, 1.0), 4)
                column_metadata["primary_key_candidate_reasons"] = reasons
                column.metadata_json = column_metadata

            candidates.sort(key=lambda item: item["score"], reverse=True)
            pk_candidates_by_table[table.id] = candidates
            candidate_pk_count += len(candidates)

            table_metadata = dict(table.metadata_json or {})
            table_metadata["candidate_primary_keys"] = candidates
            table.metadata_json = table_metadata

        inferred_candidates: list[dict[str, Any]] = []
        candidate_fk_count = 0
        for from_table in tables:
            source_columns = columns_by_table.get(from_table.id, [])
            for source_column in source_columns:
                fk_matches: list[dict[str, Any]] = []
                for to_table in tables:
                    if to_table.id == from_table.id:
                        continue
                    pk_candidates = pk_candidates_by_table.get(to_table.id, [])
                    if not pk_candidates:
                        continue

                    best: dict[str, Any] | None = None
                    for pk_candidate in pk_candidates:
                        score, reasons = self._relationship_score(
                            from_table=from_table,
                            source_column=source_column,
                            to_table=to_table,
                            to_column_name=pk_candidate["column"],
                            source_profile=profile_by_table_id.get(from_table.id),
                            target_profile=profile_by_table_id.get(to_table.id),
                        )
                        if score < 0.6:
                            continue

                        candidate = {
                            "from_table_id": from_table.id,
                            "from_table_name": from_table.name,
                            "from_column_name": source_column.name,
                            "to_table_id": to_table.id,
                            "to_table_name": to_table.name,
                            "to_column_name": pk_candidate["column"],
                            "relationship_type": "many_to_one",
                            "confidence_score": round(min(score, 1.0), 4),
                            "rationale": "; ".join(reasons),
                            "reasons": reasons,
                            "inference_method": "heuristic_v1",
                        }
                        if best is None or candidate["confidence_score"] > best["confidence_score"]:
                            best = candidate

                    if best is not None:
                        fk_matches.append(best)

                if fk_matches:
                    fk_matches.sort(key=lambda item: item["confidence_score"], reverse=True)
                    best_fk = fk_matches[0]
                    inferred_candidates.append(best_fk)
                    candidate_fk_count += 1
                    column_metadata = dict(source_column.metadata_json or {})
                    column_metadata["foreign_key_candidates"] = [
                        {
                            "to_table": item["to_table_name"],
                            "to_column": item["to_column_name"],
                            "score": item["confidence_score"],
                            "reasons": item["reasons"],
                        }
                        for item in fk_matches[:3]
                    ]
                    source_column.metadata_json = column_metadata

        existing_non_pending = {
            (
                row.from_source_table_id,
                row.from_column_name.lower(),
                row.to_source_table_id,
                row.to_column_name.lower(),
            )
            for row in db.scalars(
                select(TableRelationship).where(
                    TableRelationship.source_connection_id == connection.id,
                    TableRelationship.review_status.in_(["accepted", "rejected"]),
                )
            ).all()
        }

        db.execute(
            delete(TableRelationship).where(
                TableRelationship.source_connection_id == connection.id,
                TableRelationship.review_status == "pending",
            )
        )

        created = 0
        for candidate in inferred_candidates:
            identity = (
                candidate["from_table_id"],
                candidate["from_column_name"].lower(),
                candidate["to_table_id"],
                candidate["to_column_name"].lower(),
            )
            if identity in existing_non_pending:
                continue
            db.add(
                TableRelationship(
                    source_connection_id=connection.id,
                    from_source_table_id=candidate["from_table_id"],
                    to_source_table_id=candidate["to_table_id"],
                    from_column_name=candidate["from_column_name"],
                    to_column_name=candidate["to_column_name"],
                    relationship_type=candidate["relationship_type"],
                    confidence_score=candidate["confidence_score"],
                    inference_method=candidate["inference_method"],
                    rationale=candidate["rationale"],
                    review_status="pending",
                    metadata_json={
                        "inferred": True,
                        "signals": candidate["reasons"],
                    },
                )
            )
            created += 1

        db.flush()
        return SchemaInferenceResult(
            table_count=len(tables),
            candidate_primary_keys=candidate_pk_count,
            candidate_foreign_keys=candidate_fk_count,
            relationships_created=created,
        )

    def _relationship_score(
        self,
        *,
        from_table: SourceTable,
        source_column: SourceColumn,
        to_table: SourceTable,
        to_column_name: str,
        source_profile: SourceProfile | None,
        target_profile: SourceProfile | None,
    ) -> tuple[float, list[str]]:
        score = 0.0
        reasons: list[str] = []

        source_name = source_column.name.lower()
        to_table_name = to_table.name.lower()
        to_table_singular = to_table_name[:-1] if to_table_name.endswith("s") else to_table_name
        target_column = to_column_name.lower()

        if source_name in {f"{to_table_name}_id", f"{to_table_singular}_id"}:
            score += 0.45
            reasons.append("column_name_matches_target_table")
        elif source_name == target_column and source_name != "id":
            score += 0.28
            reasons.append("column_name_matches_target_key")
        elif source_name.endswith("_id") and target_column == "id":
            score += 0.2
            reasons.append("generic_id_suffix_match")

        source_family = self._type_family(source_column.data_type)
        target_family = self._target_column_family(target_profile, target_column)
        if target_family is None:
            target_family = source_family
        if source_family == target_family and source_family != "unknown":
            score += 0.2
            reasons.append("datatype_compatible")

        overlap_ratio = self._overlap_ratio(source_profile, target_profile, source_name, target_column)
        if overlap_ratio is not None and overlap_ratio > 0:
            overlap_score = min(0.35, overlap_ratio * 0.35)
            score += overlap_score
            reasons.append(f"sample_overlap={round(overlap_ratio, 4)}")

        if from_table.name.lower() == to_table.name.lower():
            score -= 0.2

        return score, reasons

    @staticmethod
    def _target_column_family(profile: SourceProfile | None, column_name: str) -> str | None:
        if profile is None or not isinstance(profile.profile_json, dict):
            return None
        sample_rows = profile.profile_json.get("sample_rows")
        if not isinstance(sample_rows, list):
            return None
        for row in sample_rows:
            if not isinstance(row, dict):
                continue
            if column_name in row and row[column_name] is not None:
                return SchemaIntelligenceService._value_family(row[column_name])
        return None

    @staticmethod
    def _overlap_ratio(
        source_profile: SourceProfile | None,
        target_profile: SourceProfile | None,
        source_column_name: str,
        target_column_name: str,
    ) -> float | None:
        source_values = SchemaIntelligenceService._sample_values(source_profile, source_column_name)
        target_values = SchemaIntelligenceService._sample_values(target_profile, target_column_name)
        if not source_values or not target_values:
            return None
        intersection = source_values.intersection(target_values)
        return len(intersection) / max(1, min(len(source_values), len(target_values)))

    @staticmethod
    def _sample_values(profile: SourceProfile | None, column_name: str) -> set[str]:
        if profile is None or not isinstance(profile.profile_json, dict):
            return set()
        sample_rows = profile.profile_json.get("sample_rows")
        if not isinstance(sample_rows, list):
            return set()
        values: set[str] = set()
        for row in sample_rows:
            if not isinstance(row, dict):
                continue
            value = row.get(column_name)
            if value is None:
                continue
            text = str(value).strip()
            if text:
                values.add(text)
        return values

    @staticmethod
    def _type_family(value: str | None) -> str:
        if value is None:
            return "unknown"
        normalized = value.strip().lower()
        if any(token in normalized for token in ["int", "bigint", "smallint", "serial"]):
            return "integer"
        if any(token in normalized for token in ["float", "double", "decimal", "numeric", "real"]):
            return "numeric"
        if "uuid" in normalized:
            return "uuid"
        if any(token in normalized for token in ["char", "text", "string", "varchar"]):
            return "string"
        if any(token in normalized for token in ["date", "time"]):
            return "datetime"
        return "unknown"

    @staticmethod
    def _value_family(value: Any) -> str:
        if isinstance(value, bool):
            return "boolean"
        if isinstance(value, int):
            return "integer"
        if isinstance(value, float):
            return "numeric"
        return "string"

    @staticmethod
    def _to_int(value: Any) -> int | None:
        try:
            if value is None:
                return None
            return int(value)
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _to_float(value: Any) -> float | None:
        try:
            if value is None:
                return None
            return float(value)
        except Exception:  # noqa: BLE001
            return None


schema_intelligence_service = SchemaIntelligenceService()
