from ..LLMinterface import LLMInterface
import logging
from ..LLMEnums import CoHereEnums, DocumentTypeEnum
import cohere
from typing import List, Union
from opentelemetry import trace

tracer = trace.get_tracer(__name__)


class CoHereProvider(LLMInterface):

    def __init__(self, api_key: str,
                 default_input_max_characters: int=1000,
                 default_generation_max_output_tokens: int=1000,
                 default_generation_temperature: float=0.1):
        
        self.api_key =api_key

        self.default_input_max_characters = default_input_max_characters
        self.default_generation_max_output_tokens = default_generation_max_output_tokens
        self.default_generation_temperature = default_generation_temperature

        self.generation_model_id = None

        self.embedding_model_id = None
        self.embedding_size = None

        self.client = cohere.Client(api_key= self.api_key)
        self.enums = CoHereEnums
        self.logger = logging.getLogger(__name__)
    
    def set_generation_model(self, model_id: str):
        self.generation_model_id = model_id

    def set_embedding_model(self,model_id: str, embedding_size: int):
        self.embedding_model_id = model_id
        self.embedding_size = embedding_size

    def process_text(self, text: str):
        return text[:self.default_input_max_characters].strip()
    
    def generate_text(self, prompt: str, chat_history: list=[], max_output_tokens: int=None, temperature: float = None):
        
        if not self.client :
            self.logger.error("Cohere client was not set")
            return None
        
        if not self.generation_model_id :
            self.logger.error("Generation model for Cohere client was not set")
            return None

        max_output_tokens = max_output_tokens if max_output_tokens else self.default_generation_max_output_tokens
        temperature = temperature if temperature else self.default_generation_temperature

        with tracer.start_as_current_span("llm_generation") as span:
            span.set_attribute("llm.provider", "Cohere")
            span.set_attribute("llm.model", self.generation_model_id)

            response = self.client.chat(
                    model=self.generation_model_id,
                    chat_history=chat_history,
                    message=self.construct_prompt(prompt),
                    temperature=temperature,
                    max_completion_tokens=max_output_tokens
                    )

            if not response or not response.text:
                self.logger.error("Error while generating text with Cohere") 

            if hasattr(response, 'usage') and response.usage:
                span.set_attribute("llm.tokens.prompt", response.usage.prompt_tokens)
                span.set_attribute("llm.tokens.completion", response.usage.completion_tokens)
                span.set_attribute("llm.tokens.total", response.usage.total_tokens)
                
            return response.text

    def embed_text(self, text: Union[str, List[str]], document_type: str = None):
        if not self.client :
            self.logger.error("Cohere client was not set")
            return None
        if isinstance(text, str):
            text = [text]
            
        if not self.embedding_model_id :
            self.logger.error("Embedding model for Cohere client was not set")
            return None
        
        input_type = CoHereEnums.DOCUMENT.value
        if document_type == DocumentTypeEnum.QUERY.value:
            input_type = CoHereEnums.QUERY.value
        
        with tracer.start_as_current_span("llm_embedding") as span:

            span.set_attribute("llm.provider", "Cohere")
            span.set_attribute("llm.model", self.embedding_model_id)
            span.set_attribute("embedding.input_texts_count", len(text))

            response = self.client.embed(
                model = self.embedding_model_id,
                texts= [self.process_text(t) for t in text],
                input_type=input_type,
                embedding_types=['float']
            )
            if not response or not response.embeddings or not response.embeddings.float:
                self.logger.error("Error while embedding text with Cohere") 
                return None
            
            if hasattr(response, 'usage') and response.usage:
                span.set_attribute("llm.tokens.prompt", response.usage.prompt_tokens)
                span.set_attribute("llm.tokens.total", response.usage.total_tokens)
            
            if response.embeddings:
                span.set_attribute("embedding.dimensions", len(response.embeddings.float))

            return [embedding for embedding in response.embeddings.float]
    
    def construct_prompt(self, prompt: str, role: str):

        return {
            "role":role,
            "text":prompt
        }