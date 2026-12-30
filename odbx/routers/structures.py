""" odbx version of optimade.server.routers.structures.py, including templates. """

from typing import Union

from pymongo import IndexModel
from fastapi import APIRouter, Depends, HTTPException
from starlette.requests import Request
from starlette.responses import StreamingResponse

from optimade.models import (
    ErrorResponse,
    StructureResource,
    StructureResponseOne,
    StructureResponseMany,
)
from optimade.server.config import CONFIG
from optimade.server.query_params import SingleEntryQueryParams, EntryListingQueryParams
from optimade.server.routers.utils import get_single_entry, get_entries
from optimade.server.mappers import StructureMapper

from matador.utils.chem_utils import get_stoich_from_formula

from ..templates import TEMPLATES
from ..models.structure import MatadorStructureResource
from ..utils import optimade_to_basic_cif
from ..entry_collections import CLIENT, OdbxMongoCollection


class MatadorStructureMapper(StructureMapper):
    ENTRY_RESOURCE_CLASS = MatadorStructureResource


router = APIRouter()


structures_coll = OdbxMongoCollection(
    name=CONFIG.structures_collection,
    database=CONFIG.mongo_database,
    resource_cls=MatadorStructureResource,
    resource_mapper=MatadorStructureMapper,
    indexes=[IndexModel("id", unique=True)],
)


@router.get(
    "/structures",
    response_model=Union[StructureResponseMany, ErrorResponse],
    response_model_exclude_unset=True,
    tags=["Structure"],
)
@router.get(
    "/structures/?",
    response_model=Union[StructureResponseMany, ErrorResponse],
    response_model_exclude_unset=True,
    tags=["Structure"],
)
def get_structures(request: Request, params: EntryListingQueryParams = Depends()):

    context = {"request": request}

    try:
        response = get_entries(
            collection=structures_coll,
            request=request,
            params=params,
        )

    except Exception as exc:
        context.update(query_error=exc, query_str=str(request.url).split("filter=")[-1])

        return TEMPLATES.TemplateResponse(request, "error.html", context)

    if isinstance(response, dict):
        context.update(query=response.get("meta", {}).query.representation)
    else:
        context.update(query=response.meta.query.representation)

    if isinstance(response, dict):
        data_returned = response.get("meta", {}).data_returned
        data = response.get("data", [])
    else:
        data_returned = response.meta.data_returned
        data = response.data

    if data_returned < 1:
        return TEMPLATES.TemplateResponse(request, "no_structures_found.html", context)

    context.update(
        {
            "odbx_title": "odbx",
            "odbx_blurb": "the open database of xtals",
            "odbx_about": 'odbx is a public database of crystal structures from the group of <a href="https://ajm143.github.io">Dr Andrew Morris</a> at the University of Birmingham.',
            "data_available": data_returned,
            "results": data,
            "n_results": len(data),
        }
    )

    return TEMPLATES.TemplateResponse(request, "structures.html", context)


@router.get(
    "/structures/{entry_id:path}",
    response_model=Union[StructureResponseOne, ErrorResponse],
    response_model_exclude_unset=True,
    tags=["Structure"],
)
def get_single_structure(
    request: Request, entry_id: str, params: SingleEntryQueryParams = Depends()
):

    response = get_single_entry(
        collection=structures_coll,
        entry_id=entry_id,
        request=request,
        params=params,
    )

    context = {"request": request, "entry_id": entry_id}

    if not response["data"]:
        return TEMPLATES.TemplateResponse(
            request, "structure_not_found.html", context, status_code=404
        )

    structure = StructureResource(**response["data"])

    stoichiometry = get_stoich_from_formula(
        structure.attributes.chemical_formula_descriptive
    )
    for ind, (elem, num) in enumerate(stoichiometry):
        if num - int(num) > 1e-5:
            raise RuntimeError("Unable to cast formula to correct format")
        stoichiometry[ind][1] = int(num)

    context.update(
        {
            "odbx_title": "odbx",
            "odbx_blurb": "the open database of xtals",
            "odbx_about": 'odbx is a public database of crystal structures from the group of <a href="https://ajm143.github.io">Dr Andrew Morris</a> at the University of Birmingham.',
            "odbx_cif_string": optimade_to_basic_cif(structure),
            "structure_info": response,
            "cif_link": str(request.url).replace("structures/", "cif/"),
            "stoichiometry": stoichiometry,
        }
    )

    return TEMPLATES.TemplateResponse(request, "structure.html", context)


@router.get(
    "/cif/{entry_id:path}",
    response_model=Union[StructureResponseOne, ErrorResponse],
    response_model_exclude_unset=True,
    tags=["Structure"],
)
def get_single_cif(
    request: Request, entry_id: str, params: SingleEntryQueryParams = Depends()
):
    from optimade.adapters import Structure

    response = get_single_entry(
        collection=structures_coll,
        entry_id=entry_id,
        request=request,
        params=params,
    )

    if not response["data"]:
        raise HTTPException(status_code=404, detail="Structure not found")

    adapter = Structure(response["data"])
    filename = entry_id.replace("/", "_") + ".cif"
    headers = {
        "Content-Type": "text/plain",
        "Content-Disposition": f"attachment;filename={filename};",
    }
    cif_list = adapter.as_cif.split("\n")
    num_lines = len(cif_list)
    cif_generator = (
        f"{line}\n" if ind != num_lines - 1 else line
        for ind, line in enumerate(cif_list)
    )
    return StreamingResponse(
        cif_generator,
        media_type="text/plain",
        headers=headers,
    )
