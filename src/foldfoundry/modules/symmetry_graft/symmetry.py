"""Symmetry and packing metadata inspection."""

from collections.abc import Iterable
from itertools import product
from pathlib import Path
from typing import Any

from foldfoundry import __version__
from foldfoundry.modules.symmetry_graft.indexing import summarize_chains
from foldfoundry.modules.symmetry_graft.models import (
    SymmetryContext,
    SymmetryInspectionReport,
    Transform,
)
from foldfoundry.modules.symmetry_graft.structure_io import (
    gemmi_version,
    load_mmcif_block,
    load_structure,
)

IDENTITY_ROTATION = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
ZERO_TRANSLATION = [0.0, 0.0, 0.0]


def inspect_structure(path: Path) -> SymmetryInspectionReport:
    """Inspect a PDB/mmCIF file for symmetry and packing preservation options."""
    handle = load_structure(path)
    chains = summarize_chains(handle.atoms)
    contexts: list[SymmetryContext] = []
    warnings: list[str] = []

    if handle.format == "mmcif":
        block = load_mmcif_block(handle.source_path)
        contexts.extend(_mmcif_biological_assemblies(block))
        ncs_context = _mmcif_ncs_context(block)
        if ncs_context is not None:
            contexts.append(ncs_context)
        crystal_context = _mmcif_crystal_context(block)
        if crystal_context is not None:
            contexts.append(crystal_context)
    else:
        lines = handle.source_path.read_text(encoding="utf-8", errors="replace").splitlines()
        contexts.extend(_pdb_biomt_contexts(lines))
        ncs_context = _pdb_mtrix_context(lines)
        if ncs_context is not None:
            contexts.append(ncs_context)
        crystal_context = _pdb_crystal_context(lines)
        if crystal_context is not None:
            contexts.append(crystal_context)

    if not contexts:
        warnings.append("no biological assembly, NCS, or crystal symmetry metadata detected")
    biological_count = sum(context.mode == "biological_assembly" for context in contexts)
    if biological_count > 1:
        warnings.append("multiple biological assemblies detected; require explicit assembly choice")

    contexts.append(_deposited_context())
    return SymmetryInspectionReport(
        source_path=str(handle.source_path),
        format=handle.format,
        structure_name=handle.structure_name,
        model_count=len({atom.model_id for atom in handle.atoms}),
        chain_count=len({(atom.model_id, atom.chain_id) for atom in handle.atoms}),
        atom_count=len(handle.atoms),
        chains=chains,
        coordinate_frame=handle.coordinate_frame,
        symmetry_contexts=contexts,
        warnings=warnings,
        dependency_versions={
            "foldfoundry": __version__,
            "gemmi": gemmi_version(),
        },
    )


def _mmcif_biological_assemblies(block: Any) -> list[SymmetryContext]:
    assemblies = _category(block, "_pdbx_struct_assembly.")
    assembly_gen = _category(block, "_pdbx_struct_assembly_gen.")
    oper_list = _category(block, "_pdbx_struct_oper_list.")
    assembly_ids = _ordered_unique(
        _column(assemblies, "id") or _column(assembly_gen, "assembly_id")
    )
    operator_map = _mmcif_operator_map(oper_list, source="mmcif_assembly")
    contexts: list[SymmetryContext] = []
    for assembly_id in assembly_ids:
        row_indices = [
            index
            for index, value in enumerate(_column(assembly_gen, "assembly_id"))
            if value == assembly_id
        ]
        chain_operator_mapping: dict[str, list[str]] = {}
        expression_operator_map: dict[str, Transform] = {}
        raw_expressions: list[str] = []
        warnings: list[str] = []
        for index in row_indices:
            expression = _column_value(assembly_gen, "oper_expression", index) or "1"
            raw_expressions.append(expression)
            operators_from_expression, missing = _operators_from_expression(
                expression,
                operator_map,
            )
            operator_ids = [operator.id for operator in operators_from_expression]
            expression_operator_map.update(
                {operator.id: operator for operator in operators_from_expression}
            )
            chains = _split_csv(_column_value(assembly_gen, "asym_id_list", index) or "")
            for chain_id in chains:
                chain_operator_mapping.setdefault(chain_id, [])
                chain_operator_mapping[chain_id].extend(operator_ids)
            if missing:
                warnings.append(
                    "operator matrix missing for IDs: " + ", ".join(_ordered_unique(missing))
                )

        selected_operator_ids = _ordered_unique(
            operator_id
            for operator_ids in chain_operator_mapping.values()
            for operator_id in operator_ids
        )
        operators = [
            expression_operator_map[operator_id]
            for operator_id in selected_operator_ids
            if operator_id in expression_operator_map
        ]
        contexts.append(
            SymmetryContext(
                mode="biological_assembly",
                assembly_id=assembly_id,
                description=_assembly_description(assemblies, assembly_id),
                operators=operators,
                chain_operator_mapping={
                    chain_id: _ordered_unique(operator_ids)
                    for chain_id, operator_ids in sorted(chain_operator_mapping.items())
                },
                source_metadata={
                    "source": "mmcif",
                    "oper_expressions": ";".join(raw_expressions),
                },
                warnings=warnings,
            )
        )
    return contexts


def _mmcif_ncs_context(block: Any) -> SymmetryContext | None:
    ncs_oper = _category(block, "_struct_ncs_oper.")
    operators = _mmcif_operator_map(ncs_oper, source="mtrix")
    if not operators:
        return None
    return SymmetryContext(
        mode="ncs",
        description="NCS operators from mmCIF _struct_ncs_oper metadata",
        operators=list(operators.values()),
        source_metadata={"source": "mmcif", "category": "_struct_ncs_oper"},
    )


def _mmcif_crystal_context(block: Any) -> SymmetryContext | None:
    unit_cell = _mmcif_unit_cell(block)
    space_group = _first_present(
        _find_value(block, "_space_group.name_H-M_alt"),
        _find_value(block, "_space_group.name_H-M_full"),
        _find_value(block, "_symmetry.space_group_name_H-M"),
    )
    if not unit_cell and space_group is None:
        return None
    warnings = []
    if not unit_cell or space_group is None:
        warnings.append("crystal packing metadata is incomplete")
    return SymmetryContext(
        mode="crystal_packing",
        description="Crystal packing from mmCIF unit cell and space group metadata",
        unit_cell=unit_cell,
        space_group=space_group,
        source_metadata={"source": "mmcif"},
        warnings=warnings,
    )


def _pdb_biomt_contexts(lines: list[str]) -> list[SymmetryContext]:
    assembly_id = "1"
    chain_ids: list[str] = []
    row_values: dict[tuple[str, int], tuple[list[float], float]] = {}
    for line in lines:
        if line.startswith("REMARK 350 BIOMOLECULE:"):
            assembly_id = line.partition(":")[2].strip() or assembly_id
            continue
        if line.startswith("REMARK 350 APPLY THE FOLLOWING TO CHAINS:"):
            chain_ids.extend(_split_csv(line.partition(":")[2]))
            continue
        if "BIOMT" not in line:
            continue
        parsed = _parse_pdb_matrix_row(line, "BIOMT")
        if parsed is not None:
            row_number, serial, rotation_row, translation_value = parsed
            row_values[(serial, row_number)] = (rotation_row, translation_value)

    operators = _transforms_from_row_values(row_values, prefix="biomt", source="biomt")
    if not operators:
        return []
    operator_ids = [operator.id for operator in operators]
    return [
        SymmetryContext(
            mode="biological_assembly",
            assembly_id=assembly_id,
            description="Biological assembly from PDB REMARK 350 BIOMT records",
            operators=operators,
            chain_operator_mapping={
                chain_id: operator_ids for chain_id in _ordered_unique(chain_ids)
            },
            source_metadata={"source": "pdb", "record": "REMARK 350 BIOMT"},
        )
    ]


def _pdb_mtrix_context(lines: list[str]) -> SymmetryContext | None:
    row_values: dict[tuple[str, int], tuple[list[float], float]] = {}
    for line in lines:
        if not line.startswith("MTRIX"):
            continue
        parsed = _parse_pdb_matrix_row(line, "MTRIX")
        if parsed is not None:
            row_number, serial, rotation_row, translation_value = parsed
            row_values[(serial, row_number)] = (rotation_row, translation_value)
    operators = _transforms_from_row_values(row_values, prefix="mtrix", source="mtrix")
    if not operators:
        return None
    return SymmetryContext(
        mode="ncs",
        description="NCS operators from PDB MTRIX records",
        operators=operators,
        source_metadata={"source": "pdb", "record": "MTRIX"},
    )


def _pdb_crystal_context(lines: list[str]) -> SymmetryContext | None:
    cryst1 = next((line for line in lines if line.startswith("CRYST1")), None)
    if cryst1 is None:
        return None
    parsed = _parse_pdb_cryst1(cryst1)
    if parsed is None:
        return SymmetryContext(
            mode="crystal_packing",
            description="Crystal packing from PDB CRYST1 record",
            source_metadata={"source": "pdb", "record": "CRYST1"},
            warnings=["CRYST1 record is incomplete"],
        )
    unit_cell, space_group = parsed
    return SymmetryContext(
        mode="crystal_packing",
        description="Crystal packing from PDB CRYST1 record",
        unit_cell=unit_cell,
        space_group=space_group,
        source_metadata={"source": "pdb", "record": "CRYST1"},
    )


def _parse_pdb_cryst1(line: str) -> tuple[dict[str, float], str | None] | None:
    try:
        unit_cell = {
            "a": float(line[6:15]),
            "b": float(line[15:24]),
            "c": float(line[24:33]),
            "alpha": float(line[33:40]),
            "beta": float(line[40:47]),
            "gamma": float(line[47:54]),
        }
    except ValueError:
        return _parse_pdb_cryst1_split(line)
    space_group = line[55:66].strip() or None
    return unit_cell, space_group


def _parse_pdb_cryst1_split(line: str) -> tuple[dict[str, float], str | None] | None:
    parts = line.split()
    if len(parts) < 7:
        return None
    unit_cell = {
        "a": _float_or_zero(parts[1]),
        "b": _float_or_zero(parts[2]),
        "c": _float_or_zero(parts[3]),
        "alpha": _float_or_zero(parts[4]),
        "beta": _float_or_zero(parts[5]),
        "gamma": _float_or_zero(parts[6]),
    }
    space_group_parts = parts[7:]
    if len(space_group_parts) > 1 and space_group_parts[-1].isdigit():
        space_group_parts = space_group_parts[:-1]
    space_group = " ".join(space_group_parts) if space_group_parts else None
    return unit_cell, space_group


def _deposited_context() -> SymmetryContext:
    return SymmetryContext(
        mode="deposited",
        description="Use current deposited/source coordinates without symmetry expansion",
        operators=[
            Transform(
                id="identity",
                name="identity",
                rotation=IDENTITY_ROTATION,
                translation=ZERO_TRANSLATION,
                source="deposited",
            )
        ],
        source_metadata={"source": "deposited_coordinates"},
    )


def _category(block: Any, prefix: str) -> dict[str, list[str]]:
    try:
        raw = block.find_mmcif_category(prefix)
    except Exception:
        return {}
    category: dict[str, list[str]] = {}
    for column_index, key in enumerate(raw.tags):
        normalized_key = str(key)
        if normalized_key.startswith(prefix):
            normalized_key = normalized_key[len(prefix) :]
        normalized_key = normalized_key.removeprefix("_")
        if "." in normalized_key:
            normalized_key = normalized_key.rsplit(".", 1)[1]
        category[normalized_key] = [
            _normalize_cif_value(value) for value in raw.column(column_index)
        ]
    return category


def _column(category: dict[str, list[str]], name: str) -> list[str]:
    return category.get(name, [])


def _column_value(category: dict[str, list[str]], name: str, index: int) -> str | None:
    values = _column(category, name)
    if index >= len(values):
        return None
    return values[index]


def _find_value(block: Any, name: str) -> str | None:
    try:
        return _normalize_cif_value(block.find_value(name))
    except Exception:
        return None


def _normalize_cif_value(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text in {"", ".", "?", "None"}:
        return ""
    return text.strip("'\"")


def _assembly_description(assemblies: dict[str, list[str]], assembly_id: str) -> str:
    ids = _column(assemblies, "id")
    for index, value in enumerate(ids):
        if value != assembly_id:
            continue
        details = _column_value(assemblies, "details", index)
        oligomer = _column_value(assemblies, "oligomeric_details", index)
        count = _column_value(assemblies, "oligomeric_count", index)
        parts = [part for part in (details, oligomer, f"count={count}" if count else None) if part]
        if parts:
            return "Biological assembly " + assembly_id + " (" + ", ".join(parts) + ")"
    return "Biological assembly " + assembly_id


def _mmcif_operator_map(
    category: dict[str, list[str]],
    *,
    source: str,
) -> dict[str, Transform]:
    ids = _column(category, "id")
    transforms: dict[str, Transform] = {}
    for index, operator_id in enumerate(ids):
        rotation = [
            [
                _float_or_zero(_column_value(category, f"matrix[{row}][{column}]", index))
                for column in range(1, 4)
            ]
            for row in range(1, 4)
        ]
        translation = [
            _float_or_zero(_column_value(category, f"vector[{row}]", index)) for row in range(1, 4)
        ]
        if rotation == [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]:
            continue
        transforms[operator_id] = Transform(
            id=operator_id,
            name=_column_value(category, "type", index) or operator_id,
            rotation=rotation,
            translation=translation,
            source=source,  # type: ignore[arg-type]
        )
    return transforms


def _operator_ids_from_expression(expression: str) -> list[str]:
    cleaned = expression.replace("(", ",").replace(")", ",")
    operator_ids: list[str] = []
    for token in _split_csv(cleaned):
        if "-" in token:
            start, _, end = token.partition("-")
            if start.isdigit() and end.isdigit():
                operator_ids.extend(str(value) for value in range(int(start), int(end) + 1))
                continue
        operator_ids.append(token)
    return _ordered_unique(operator_ids)


def _operators_from_expression(
    expression: str,
    operator_map: dict[str, Transform],
) -> tuple[list[Transform], list[str]]:
    groups = _operator_expression_groups(expression)
    operators: list[Transform] = []
    missing: list[str] = []
    for operator_ids in product(*groups):
        components: list[Transform] = []
        for operator_id in operator_ids:
            operator = operator_map.get(operator_id)
            if operator is None:
                missing.append(operator_id)
                continue
            components.append(operator)
        if len(components) != len(operator_ids):
            continue
        operators.append(_compose_operator_components(components))
    return operators, _ordered_unique(missing)


def _operator_expression_groups(expression: str) -> list[list[str]]:
    stripped = expression.strip()
    if not stripped:
        return [["1"]]
    if "(" not in stripped:
        return [_operator_ids_from_expression(stripped)]

    groups: list[list[str]] = []
    position = 0
    while position < len(stripped):
        character = stripped[position]
        if character in " \t,;":
            position += 1
            continue
        if character != "(":
            next_position = stripped.find("(", position)
            token = stripped[position:] if next_position == -1 else stripped[position:next_position]
            groups.append(_operator_ids_from_expression(token))
            position = len(stripped) if next_position == -1 else next_position
            continue
        end = stripped.find(")", position + 1)
        if end == -1:
            groups.append(_operator_ids_from_expression(stripped[position + 1 :]))
            break
        groups.append(_operator_ids_from_expression(stripped[position + 1 : end]))
        position = end + 1
    return [group for group in groups if group] or [["1"]]


def _compose_operator_components(components: list[Transform]) -> Transform:
    if len(components) == 1:
        return components[0]
    composed = components[0]
    for component in components[1:]:
        composed = _compose_transforms(composed, component)
    return Transform(
        id="x".join(component.id for component in components),
        name="composed " + " x ".join(component.id for component in components),
        rotation=composed.rotation,
        translation=composed.translation,
        source=composed.source,
    )


def _compose_transforms(first: Transform, second: Transform) -> Transform:
    rotation = [
        [
            sum(second.rotation[row][inner] * first.rotation[inner][column] for inner in range(3))
            for column in range(3)
        ]
        for row in range(3)
    ]
    translation = [
        sum(second.rotation[row][inner] * first.translation[inner] for inner in range(3))
        + second.translation[row]
        for row in range(3)
    ]
    return Transform(
        id=f"{first.id}x{second.id}",
        name=f"{first.name} x {second.name}",
        rotation=rotation,
        translation=translation,
        source=first.source,
    )


def _mmcif_unit_cell(block: Any) -> dict[str, float]:
    fields = {
        "a": "_cell.length_a",
        "b": "_cell.length_b",
        "c": "_cell.length_c",
        "alpha": "_cell.angle_alpha",
        "beta": "_cell.angle_beta",
        "gamma": "_cell.angle_gamma",
    }
    values = {key: _float_or_zero(_find_value(block, field)) for key, field in fields.items()}
    return values if any(value > 0.0 for value in values.values()) else {}


def _parse_pdb_matrix_row(
    line: str,
    record: str,
) -> tuple[int, str, list[float], float] | None:
    marker = f"{record}"
    try:
        row_number = int(line[line.index(marker) + len(marker)])
    except (ValueError, IndexError):
        return None
    parts = line.split()
    try:
        marker_index = next(index for index, part in enumerate(parts) if part.startswith(record))
        serial = parts[marker_index + 1]
        rotation = [float(parts[marker_index + offset]) for offset in (2, 3, 4)]
        translation = float(parts[marker_index + 5])
    except (StopIteration, IndexError, ValueError):
        return None
    return row_number, serial, rotation, translation


def _transforms_from_row_values(
    row_values: dict[tuple[str, int], tuple[list[float], float]],
    *,
    prefix: str,
    source: str,
) -> list[Transform]:
    serials = _ordered_unique(serial for serial, _row in row_values)
    transforms: list[Transform] = []
    for serial in serials:
        rows = [row_values.get((serial, row)) for row in range(1, 4)]
        if any(row is None for row in rows):
            continue
        rotation = [row[0] for row in rows if row is not None]
        translation = [row[1] for row in rows if row is not None]
        transforms.append(
            Transform(
                id=f"{prefix}_{serial}",
                name=f"{prefix.upper()} {serial}",
                rotation=rotation,
                translation=translation,
                source=source,  # type: ignore[arg-type]
            )
        )
    return transforms


def _split_csv(value: str) -> list[str]:
    return [part.strip() for part in value.replace(";", ",").split(",") if part.strip()]


def _ordered_unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _float_or_zero(value: object) -> float:
    if value is None:
        return 0.0
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return 0.0


def _first_present(*values: str | None) -> str | None:
    for value in values:
        if value:
            return value
    return None
