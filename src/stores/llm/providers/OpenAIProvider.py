from ..LLMinterface import LLMInterface
from openai import OpenAI
import logging
from ..LLMEnums import OpenAIEnums
from typing import List, Union
from opentelemetry import trace

tracer = trace.get_tracer(__name__)

class OpenAIProvider(LLMInterface):

    def __init__(self, api_key: str,api_url: str=None,
                 default_input_max_characters: int=1000,
                 default_generation_max_output_tokens: int=1000,
                 default_generation_temperature: float=0.1):
        
        self.api_key =api_key
        self.api_url =api_url
        self.default_input_max_characters = default_input_max_characters
        self.default_generation_max_output_tokens = default_generation_max_output_tokens
        self.default_generation_temperature = default_generation_temperature

        self.generation_model_id = None

        self.embedding_model_id = None
        self.embedding_size = None

        self.client = OpenAI(
            api_key= self.api_key,
            base_url= self.api_url if self.api_url and len(self.api_url) else None,
            
        )
        self.enums = OpenAIEnums
        self.logger = logging.getLogger(__name__)
    
    
    def set_generation_model(self, model_id: str):
        self.generation_model_id = model_id

    def set_embedding_model(self,model_id: str, embedding_size: int):
        self.embedding_model_id = model_id
        self.embedding_size = embedding_size

    def process_text(self, text: str):
        return text[:self.default_input_max_characters].strip()
    
    def generate_text(self, prompt: str, chat_history: list,
                           max_output_tokens: int=None, temperature: float = None):

        if chat_history is None:
            chat_history = []
        if not self.client :
            self.logger.error("OpenAI client was not set")
            return None
        
        if not self.generation_model_id :
            self.logger.error("Generation model for OpenAI client was not set")
            return None

        max_output_tokens = max_output_tokens if max_output_tokens else self.default_generation_max_output_tokens
        temperature = temperature if temperature else self.default_generation_temperature

        chat_history.append(
            self.construct_prompt(prompt=prompt, role=OpenAIEnums.USER.value)
        )

        with tracer.start_as_current_span("llm_generation") as span:
            span.set_attribute("llm.provider", "OpenAI")
            span.set_attribute("llm.model", self.generation_model_id)
            span.set_attribute("llm.request.max_tokens", max_output_tokens)

            respone = self.client.chat.completions.create(
                model= self.generation_model_id,
                messages= chat_history,
                max_completion_tokens= max_output_tokens,
                temperature=temperature
            )
            if not respone or not respone.choices or len(respone.choices) == 0 or not respone.choices[0].message:
                self.logger.error("Error while generate text with OpenAI")
                return None
            if hasattr(respone.choices[0], 'finish_reason') and respone.choices[0].finish_reason:
                span.set_attribute("llm.finish_reason", respone.choices[0].finish_reason)
                
            if hasattr(respone, 'usage') and respone.usage:
                span.set_attribute("llm.tokens.prompt", respone.usage.prompt_tokens)
                span.set_attribute("llm.tokens.completion", respone.usage.completion_tokens)
                span.set_attribute("llm.tokens.total", respone.usage.total_tokens)

            return respone.choices[0].message.content
    

    def embed_text(self, text: Union[str, List[str]], document_type: str = None):
        
        if not self.client :
            self.logger.error("OpenAI client was not set")
            return None
        
        if isinstance(text, str):
            text = [text]

        if not self.embedding_model_id :
            self.logger.error("Embedding model for OpenAI client was not set")
            return None
        with tracer.start_as_current_span("llm_embedding") as span:
            span.set_attribute("llm.provider", "OpenAI")
            span.set_attribute("llm.model", self.embedding_model_id)
            span.set_attribute("embedding.input_texts_count", len(text))
            response = self.client.embeddings.create(
                model= self.embedding_model_id,
                input=text,
            )
            if not response or not response.data or len(response.data) == 0 or not response.data[0].embedding:
                self.logger.error("Error while embedding text with OpenAI")
                return None
            
            if hasattr(response, 'usage') and response.usage:
                    span.set_attribute("llm.tokens.prompt", response.usage.prompt_tokens)
                    span.set_attribute("llm.tokens.total", response.usage.total_tokens)
                
            if response.data:
                span.set_attribute("embedding.dimensions", len(response.data[0].embedding))

            return [data.embedding for data in response.data]
    
    def construct_prompt(self, prompt: str, role: str):
        return {
            "role": role,
            "content": prompt
        }