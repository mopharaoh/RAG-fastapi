from fastapi import APIRouter,Depends, status, UploadFile, Request
import os
from fastapi.responses import JSONResponse
from helpers.config import get_settings, Settings
from controllers import DataController,ProjectController, ProcessController
from models import ResponseSignal
from .schemes.data import ProcessRequest 
from models.ProjectModel import ProjectModel
from models.ChunkModel import ChunkModel
from models.AssetModel import AssetModel
from models.db_schemes import DataChunk, Asset
from models.enums.AssetTypeEnum import AssetTypeEnum
from controllers import NLPController
import aiofiles
import logging
from tasks.file_processing import process_project_file
from tasks.process_workflow import process_and_push_task


logger = logging.getLogger('uvicorn.error')
data_router = APIRouter(
    prefix="/api/v1/data",
    tags=["api_v1", "data"],
)


@data_router.post("/upload/{project_id}")
async def upload_data(request: Request, project_id: int, file:UploadFile, # Request is added to access app
                       app_settings: Settings = Depends(get_settings)):
    
    project_model = await ProjectModel.create_instance(db_client=request.app.db_client)
    project = await project_model.get_prjoct_or_create_one(project_id=project_id)
    data_controller = DataController()
    is_valid, message = data_controller.validate_upload_file(file=file)

    if not is_valid:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST,
                             content={"message": message})
    
    project_controller = ProjectController()
    project_dir_path = project_controller.get_project_path(project_id=project_id)

    file_path, file_id = data_controller.generate_unique_filepath(orig_file_name=file.filename,
                                                          project_id=project_id)

    # Save the uploaded file in chunks to handle large files efficiently
    try:
        async with aiofiles.open(file_path,'wb') as f:
            while chunk := await file.read(app_settings.FILE_DEFAULT_CHUNK_SIZE):
                await f.write(chunk)
    except Exception as e:
        logger.error(f"Error while uploading file: {e}")
        return JSONResponse(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                             content={"message": ResponseSignal.FILE_UPLOAD_FAILED.value})
    
    # store assets into the database
    asset_model = await AssetModel.create_instance(db_client=request.app.db_client)
    asset_resource = Asset(
        asset_project_id=project.id,
        asset_type=AssetTypeEnum.FILE.value,
        asset_name=file_id,
        asset_size=os.path.getsize(file_path)
    )
    asset_record = await asset_model.create_asset(asset=asset_resource)

    return JSONResponse(status_code=status.HTTP_200_OK,
                        content={"message": ResponseSignal.FILE_UPLOAD_SUCCESS.value
                                 , "file_id": str(asset_record.id),})



@data_router.post("/process/{project_id}")
async def process(request: Request, project_id: int, process_request: ProcessRequest):

    do_reset = process_request.do_reset
    file_id = process_request.file_id
    chunk_size = process_request.chunk_size
    overlap_size = process_request.overlap_size


    # Call the Celery task to process the project file
    task = process_project_file.delay(project_id=project_id,
                                    file_id=file_id,
                                     chunk_size=chunk_size, 
                                     overlap_size=overlap_size,
                                     do_reset=do_reset)
        
    return JSONResponse({
        "message": ResponseSignal.PROCESSING_SUCCESS.value,
        "task_id": task.id
    })

@data_router.post("/process-and-push/{project_id}")
async def process_and_push(request: Request, project_id: int, process_request: ProcessRequest):

    do_reset = process_request.do_reset
    file_id = process_request.file_id
    chunk_size = process_request.chunk_size
    overlap_size = process_request.overlap_size


   
    workflow_task = process_and_push_task.delay(project_id=project_id,
                                    file_id=file_id,
                                     chunk_size=chunk_size, 
                                     overlap_size=overlap_size,
                                     do_reset=do_reset)
        
    return JSONResponse({
        "message": ResponseSignal.PROCESS_AND_PUSH_WORKFLOW_READY.value,
        "workflow_task_id": workflow_task.id
    })
