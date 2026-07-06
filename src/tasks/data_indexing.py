from celery_app import celery_app , get_setup_utils
from helpers.config import get_settings
from models.ChunkModel import ChunkModel
from models.ProjectModel import ProjectModel
from controllers import NLPController
from models import ResponseSignal
from tqdm import tqdm
import sys
import logging
import asyncio

logger = logging.getLogger(__name__)

@celery_app.task(name="tasks.data_indexing.index_data_content", bind=True,
                 autotetry_for=(Exception,),
                retry_kwargs={'max_retries': 3, 'countdown': 60})
def index_data_content(self, project_id: int, do_reset: int):
    
    return asyncio.run(_index_data_content(self, project_id, do_reset))

async def _index_data_content(task_instance, project_id: int, do_reset: int):
    
    try:
        db_engine, vectordb_client = None, None
        (db_engine, db_client, llm_provider_factory,vectordb_factory,generation_client, embedding_client,vectordb_client, template_parser) = await get_setup_utils()
        logger.info("Setup utills were loaded ")

        project_model = await ProjectModel.create_instance(db_client=db_client)
        chunk_model = await ChunkModel.create_instance(db_client=db_client)
        project = await project_model.get_prjoct_or_create_one(project_id=project_id)
        
        if not project:
            task_instance.update_state(
                state='FAILURE',
                meta={"message": ResponseSignal.PROJECT_NOT_FOUND_ERROR.value}
            )
            raise Exception(ResponseSignal.PROJECT_NOT_FOUND_ERROR.value)
        
        nlp_controller = NLPController(
            vectordb_client=vectordb_client,
            generation_client=generation_client,
            embedding_client=embedding_client,
            template_parser=template_parser
        )
        # create collection for the project if not exist
        collection_name = nlp_controller.create_collection_name(project_id=project.id)
        _ = await vectordb_client.create_collection(collection_name=collection_name,
                                                    embedding_size=embedding_client.embedding_size,
                                                        do_reset=do_reset)
        total_chunks_count = await chunk_model.get_total_chunks_count(project_id=project.id)
        pbar = tqdm(total=total_chunks_count, desc="Indexing chunks", position=0, file=sys.stdout)
        has_records = True
        page_no = 1
        inserted_items_count = 0
        idx = 0
        is_first_batch = 1

        while has_records:
            page_chunks = await chunk_model.get_project_chunks(project_id=project.id,page_no=page_no)
            if len(page_chunks):
                page_no +=1 
            if not page_chunks or len(page_chunks) == 0:
                has_records = False
                break
            
            chunks_ids = [ c.id for c in page_chunks]
            idx += len(page_chunks)

            is_inserted = await nlp_controller.index_into_vectordb(
                project=project,
                chunks=page_chunks,
                do_reset=do_reset if is_first_batch else 0,
                chunks_ids=chunks_ids
            )

            is_first_batch = 0

            if not is_inserted:
                task_instance.update_state(
                    state='FAILURE',
                    meta={"message": ResponseSignal.INSERT_INTO_VECTORDB_ERROR.value}
                )
                raise Exception(f"can not insert into vectorDB | project id : {project_id}")
            
            pbar.update(len(page_chunks))
            inserted_items_count += len(page_chunks)
        task_instance.update_state(
            state='SUCCESS',
            meta={"message": ResponseSignal.INSERT_INTO_VECTORDB_SUCCESS.value}
        )
        return {
                "message": ResponseSignal.INSERT_INTO_VECTORDB_SUCCESS.value,
                "inserted_items_count":inserted_items_count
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