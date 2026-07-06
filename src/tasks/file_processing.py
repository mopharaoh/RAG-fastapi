from celery_app import celery_app , get_setup_utils
from helpers.config import get_settings
from models import ResponseSignal
from models.ProjectModel import ProjectModel
from models.ChunkModel import ChunkModel
from models.AssetModel import AssetModel
from models.db_schemes import DataChunk
from models.enums.AssetTypeEnum import AssetTypeEnum
from controllers import NLPController, ProcessController
import logging
import asyncio
from utils.Idempotency_manager import IdempotencyManager
from opentelemetry import trace

tracer = trace.get_tracer(__name__)
logger = logging.getLogger(__name__)

@celery_app.task(name="tasks.file_processing.process_project_file", bind=True,
                 autotetry_for=(Exception,),
                 retry_kwargs={'max_retries': 3, 'countdown': 60})

def process_project_file(self,project_id: int, 
                         file_id: int, chunk_size: int, 
                         overlap_size: int ,do_reset: int):
    
    return asyncio.run(_process_project_file(self, project_id, file_id, chunk_size, overlap_size, do_reset))

async def _process_project_file(task_instance, project_id: int, 
                                file_id: int, chunk_size: int, 
                                overlap_size: int, do_reset: int):
    db_engine, vectordb_client = None, None
    try:
        (db_engine, db_client, llm_provider_factory,vectordb_factory,generation_client, embedding_client,vectordb_client, template_parser) = await get_setup_utils()
        
        idempotency_manager = IdempotencyManager(db_client,db_engine)
        task_args = {
            "project_id": project_id,
            "file_id": file_id,
            "chunk_size": chunk_size,
            "overlap_size": overlap_size,
            "do_reset": do_reset
        }
        
        task_name = "tasks.file_processing.process_project_files"

        settings = get_settings()

        should_execute, existing_task = await idempotency_manager.should_execute_task(
            task_name=task_name,
            task_args=task_args,
            celery_task_id=task_instance.request.id,
            task_time_limit=settings.CELERY_TASK_TIME_LIMIT
        )
        if not should_execute:
            logger.warning(f"can not handle the task | status: {existing_task.status}")
            return existing_task.result
        
        task_record = None 
        if existing_task:
            await idempotency_manager.update_task_status(
                execution_id=existing_task.execution_id,
                status='PENDING'
            )
            task_record = existing_task
        else:
            task_record = await idempotency_manager.create_task_record(
                task_name=task_name,
                task_args=task_args,
                celery_task_id=task_instance.request.id
            )

        await idempotency_manager.update_task_status(
            execution_id=task_record.execution_id,
            status="STARTED"
        )



        project_model = await ProjectModel.create_instance(db_client=db_client)
        project = await project_model.get_prjoct_or_create_one(project_id=project_id)
        
        process_controller = ProcessController(project_id=project_id)
        asset_model = await AssetModel.create_instance(db_client=db_client)

        nlp_controller = NLPController(
            vectordb_client=vectordb_client,
            generation_client=generation_client,
            embedding_client=embedding_client,
            template_parser=template_parser,
            
        )

        project_files_ids = {}
        if file_id:
            asset_record = await asset_model.get_asset_record(
                asset_project_id=project.id,
                asset_name=file_id)
            if asset_record is None:
                task_instance.update_state(
                    state='FAILURE',
                    meta={"message": f"File with id {file_id} not found in the project"}
                )

                await idempotency_manager.update_task_status(
                    execution_id=task_record.execution_id,
                    status="FAILURE",
                    result={"message": f"File with id {file_id} not found in the project"}
                )

                raise Exception(f"File with id {file_id} not found in the project")
            
            project_files_ids = {asset_record.id: asset_record.asset_name}

        else:
            project_files = await asset_model.get_all_project_assets(
                asset_project_id=project.id,
                asset_type=AssetTypeEnum.FILE.value
            )
            project_files_ids = {
                record.id: record.asset_name
                for record in project_files
            }
        if len(project_files_ids) == 0:
            task_instance.update_state(
                state='FAILURE',
                meta={"message": ResponseSignal.NO_FILES_TO_PROCESS.value}
            )
            await idempotency_manager.update_task_status(
                    execution_id=task_record.execution_id,
                    status="FAILURE",
                    result={"message": ResponseSignal.NO_FILES_TO_PROCESS.value}
                )
            raise Exception(ResponseSignal.NO_FILES_TO_PROCESS.value)
        
        no_records = 0
        no_of_files = 0

        chunk_model = await ChunkModel.create_instance(db_client=db_client)
        
        if do_reset == 1:
            collection_name = nlp_controller.create_collection_name(project_id=project.id)
            _ = await vectordb_client.delete_collection(collection_name=collection_name)
            
            _ = await chunk_model.delete_chunks_by_project_id(project_id=project.id)
                
        for asset_id , file_id in project_files_ids.items():
            file_content = process_controller.get_file_content(file_id=file_id)

            # Check if file content was successfully loaded
            if file_content is None:
                logger.error(f"Failed to load content for file_id: {file_id}")
                continue
                
            with tracer.start_as_current_span("document_chunking") as span:
                
                span.set_attribute("chunk.size", chunk_size)
                span.set_attribute("chunk.overlap", overlap_size)
                span.set_attribute("file.id", file_id)

                file_chunks = process_controller.process_file_content(
                    file_content=file_content,
                    file_id=file_id,
                    chunk_size=chunk_size,
                    chunk_overlap=overlap_size
                )
                if file_chunks is None or len(file_chunks) == 0:
                        logger.error(f"No chunks for file id : {file_id}")
                        span.set_attribute("chunk.total_generated", len(file_chunks))
                        pass
                
            file_chunks_records = [
                DataChunk(
                    chunk_text=chunk.page_content,
                    chunk_metadata=chunk.metadata,
                    chunk_order=i+1,
                    chunk_project_id=project.id,
                    chunk_asset_id=asset_id
                )
                for i, chunk in enumerate(file_chunks)
            ]
        

            no_records += await chunk_model.insert_many_chunks(chunks=file_chunks_records)
            no_of_files += 1
        task_instance.update_state(
            state='SUCCESS',
            meta={
                "message": ResponseSignal.PROCESSING_SUCCESS.value
            })
        await idempotency_manager.update_task_status(
                    execution_id=task_record.execution_id,
                    status="SUCCESS",
                    result={"message": ResponseSignal.PROCESSING_SUCCESS.value}
                )
        logger.warning("inserted chunks: %s, number of files processed: %s", no_records, no_of_files)
        return {
            "message": ResponseSignal.PROCESSING_SUCCESS.value,
            "Inserted_chunks": no_records,
            "Number_of_files_processed": no_of_files,
            "project_id":project_id,
            "do_reset":do_reset
        }
    except Exception as e:
        logger.error(f"Error processing project file: {str(e)}")
        raise 
    finally:
        try:    
            if db_engine:
                await db_engine.dispose()
            if vectordb_client:
                await vectordb_client.disconnect()
        except Exception as e:
            logger.error(f"Error during cleanup: {str(e)}")