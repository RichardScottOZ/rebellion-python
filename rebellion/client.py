"""Client for interacting with the Rebellion API using ROSACAP protocol."""

import base64
import hashlib
import json
import time
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
import requests


ENDPOINT = "https://userservice.rebellion.co.uk/rosacap"
APPLICATION = "2000ad"
APPLICATION_KEY = "ibzGYfeYbyVtbxDlzudDXdpwPk3u9UJ8sRin8WS7DKU="
MAX_RETRIES = 3
RETRY_DELAY = 5  # seconds
REQUEST_DELAY = 1  # seconds


@dataclass
class Medium:
    """Represents a medium (file) associated with a product."""
    id: int
    content_type: str
    file_name: str
    md5: str
    file_size: int


@dataclass
class Product:
    """Represents a product with associated media."""
    id: int
    product_code: str
    name: str
    media: List[Medium]


class RosacapParserState:
    """Parser states for ROSACAP protocol."""
    GROUND = 0
    HEAD = 1
    HEAD_DATA = 2
    PARAMETER = 3
    PARAMETER_DATA = 4
    NO_MORE = 5


class Client:
    """Client for interacting with the Rebellion API."""
    
    def __init__(self, device_id: str):
        """Initialize the client.
        
        Args:
            device_id: Unique device identifier
        """
        self.device_id = device_id
        self.security_token: Optional[str] = None
        self.renewal_token: Optional[str] = None
        self.user_id: Optional[int] = None
        self.email: Optional[str] = None
        self.password: Optional[str] = None
        self.last_request: Optional[float] = None
    
    def login(self, email_address: str, password: str) -> None:
        """Login with email and password.
        
        Args:
            email_address: User email
            password: User password
            
        Raises:
            Exception: If login fails
        """
        self.email = email_address
        self.password = password
        self._do_login()
    
    def _do_login(self) -> None:
        """Perform the login process."""
        if not self.email:
            raise Exception("No email/password stored for reauth")
        
        challenge_token = self._auth_request(self.email)
        
        # Generate ID hash
        hasher = hashlib.sha256()
        hasher.update(self.email.encode('utf-8'))
        hasher.update(b"REBELLION")
        hasher.update(self.password.encode('utf-8'))
        id_hash = hasher.digest()
        
        # Generate verify token
        hasher = hashlib.sha256()
        hasher.update(base64.b64decode(challenge_token))
        hasher.update(id_hash)
        token_bytes = hasher.digest()
        
        self._authenticate(challenge_token, base64.b64encode(token_bytes).decode('utf-8'))
    
    def _handle_rate_limit(self) -> None:
        """Handle rate limiting between requests."""
        if self.last_request is not None:
            elapsed = time.time() - self.last_request
            if elapsed < REQUEST_DELAY:
                time.sleep(REQUEST_DELAY - elapsed)
        self.last_request = time.time()
    
    def _with_retry(self, func):
        """Execute a function with retry logic.
        
        Args:
            func: Function to execute
            
        Returns:
            Result of the function
            
        Raises:
            Exception: If all retries fail
        """
        last_error = None
        for attempt in range(MAX_RETRIES):
            self._handle_rate_limit()
            try:
                return func()
            except Exception as e:
                last_error = str(e)
                if "User not authorized" in last_error:
                    # Try to reauth
                    try:
                        self._do_login()
                        continue
                    except:
                        time.sleep(RETRY_DELAY * (attempt + 1))
                        continue
                time.sleep(RETRY_DELAY * (attempt + 1))
        
        raise Exception(last_error or "Operation failed after retries")
    
    def get_entitlements(self) -> List[str]:
        """Get list of entitled product codes.
        
        Returns:
            List of product codes
        """
        def _get():
            obj = self._request("prodGetEntitlements", 100, {
                "returnType": "productCodes"
            })
            
            if not isinstance(obj, dict):
                raise Exception(f"Expected an object got: {obj}")
            
            if "productCodes" not in obj:
                raise Exception("Could not find product codes")
            
            codes = obj["productCodes"]
            if not isinstance(codes, list):
                raise Exception("Expected productCodes to be an array")
            
            return codes
        
        return self._with_retry(_get)
    
    def request_medium(self, medium_id: int) -> str:
        """Request download URL for a medium.
        
        Args:
            medium_id: ID of the medium to request
            
        Returns:
            Download URL
        """
        def _request():
            resp = self._request("prodRequestMedium", 100, {
                "application": APPLICATION,
                "mediumId": medium_id
            })
            
            if not isinstance(resp, dict):
                raise Exception(f"Expected an object, got: {resp}")
            
            if "downloadUrl" not in resp:
                raise Exception("downloadUrl not found")
            
            return resp["downloadUrl"]
        
        return self._with_retry(_request)
    
    def get_products(self, product_codes: List[str]) -> List[Product]:
        """Get products by product codes.
        
        Args:
            product_codes: List of product codes
            
        Returns:
            List of Product objects
        """
        def _get():
            result = []
            for i in range(0, len(product_codes), 5):
                chunk = product_codes[i:i+5]
                batch = self._get_products_batch(chunk)
                result.extend(batch)
                time.sleep(REQUEST_DELAY)
            return result
        
        return self._with_retry(_get)
    
    def _get_products_batch(self, product_codes: List[str]) -> List[Product]:
        """Get a batch of products (max 5 at a time).
        
        Args:
            product_codes: List of product codes (max 5)
            
        Returns:
            List of Product objects
        """
        # Generate request hash
        req_data = {
            "now": int(time.time()),
            "codes": product_codes
        }
        hasher = hashlib.sha256()
        hasher.update(json.dumps(req_data).encode('utf-8'))
        req_hash = hasher.digest()
        
        resp = self._request("prodGetProducts", 200, {
            "application": APPLICATION,
            "productIds": None,
            "productCodes": product_codes,
            "withBasicData": True,
            "id": base64.b64encode(req_hash).decode('utf-8')
        })
        
        if not isinstance(resp, list):
            raise Exception(f"Expected an array got: {resp}")
        
        products = []
        current_product = None
        
        for value in resp:
            if not isinstance(value, dict):
                continue
            
            obj_type = value.get("type", "")
            if obj_type.lower() == "product":
                # Save previous product if exists
                if current_product:
                    products.append(current_product)
                
                # Start new product
                data = value.get("data", {})
                current_product = Product(
                    id=value.get("id"),
                    product_code=data.get("productCode", ""),
                    name=data.get("name", ""),
                    media=[]
                )
            elif obj_type.lower() == "medium":
                data = value.get("data", {})
                if current_product:
                    medium = Medium(
                        id=value.get("id"),
                        content_type=data.get("contentType", ""),
                        file_name=data.get("filename", ""),
                        md5=data.get("md5", ""),
                        file_size=data.get("size", 0)
                    )
                    current_product.media.append(medium)
        
        # Don't forget the last product
        if current_product:
            products.append(current_product)
        
        return products
    
    def _request(self, request: str, version: int, parameters: Optional[Dict[str, Any]] = None) -> Any:
        """Make a ROSACAP request.
        
        Args:
            request: Request name
            version: API version
            parameters: Optional request parameters
            
        Returns:
            Response data
            
        Raises:
            Exception: If request fails
        """
        # Build request body
        req_body = "ROSACAP/200\n"
        
        head = {
            "request": request,
            "version": version,
            "objects": 1 if parameters else 0
        }
        
        if self.security_token:
            head["securityToken"] = self.security_token
        
        head_str = json.dumps(head)
        req_body += f"HEAD[{len(head_str)}@]\n{head_str}\n"
        
        if parameters:
            params_str = json.dumps(parameters)
            req_body += f"PARAMETERS[{len(params_str)}@]\n{params_str}\n"
        
        # Make request
        headers = {
            "content-type": "application/binary",
            "x-requested-with": "com.rebellion.app2000ad"
        }
        
        response = requests.post(ENDPOINT, data=req_body, headers=headers)
        response.raise_for_status()
        
        # Parse response
        return self._parse_response(response.text)
    
    def _parse_response(self, response_text: str) -> Any:
        """Parse ROSACAP response.
        
        Args:
            response_text: Response text
            
        Returns:
            Parsed response data
            
        Raises:
            Exception: If response is invalid
        """
        lines = response_text.split('\n')
        state = RosacapParserState.GROUND
        value = None
        
        for line in lines:
            if state == RosacapParserState.GROUND:
                if line.startswith("ROSACAP"):
                    state = RosacapParserState.HEAD
                else:
                    raise Exception("Invalid format returned")
            
            elif state == RosacapParserState.HEAD:
                if line.startswith("HEAD"):
                    state = RosacapParserState.HEAD_DATA
                else:
                    raise Exception(f"Expected HEAD got: {line}")
            
            elif state == RosacapParserState.HEAD_DATA:
                head = json.loads(line)
                
                if not isinstance(head, dict):
                    raise Exception(f"expected a JSON object got: {head}")
                
                response_code = head.get("responseCode", "")
                if response_code.upper() != "SUCCESS":
                    message = head.get("message", response_code)
                    raise Exception(str(message))
                
                # Save security token if present
                if "securityToken" in head:
                    self.security_token = head["securityToken"]
                
                objects = head.get("objects", 0)
                if objects == 1:
                    state = RosacapParserState.PARAMETER
                elif objects > 1:
                    state = RosacapParserState.PARAMETER
                    value = []
                else:
                    state = RosacapParserState.PARAMETER
            
            elif state == RosacapParserState.PARAMETER:
                if line.startswith("PARAMETERS") or line.startswith("OBJECT"):
                    state = RosacapParserState.PARAMETER_DATA
                elif not line.strip():
                    # Empty line, skip
                    continue
                else:
                    raise Exception(f"Expected PARAMETERS got: {line}")
            
            elif state == RosacapParserState.PARAMETER_DATA:
                if not line.strip():
                    continue
                
                parameters = json.loads(line)
                
                if isinstance(value, list):
                    value.append(parameters)
                    state = RosacapParserState.PARAMETER
                else:
                    value = parameters
                    state = RosacapParserState.NO_MORE
            
            elif state == RosacapParserState.NO_MORE:
                if line.strip():
                    raise Exception(f"Unexpected data found: {line}")
        
        return value
    
    def _auth_request(self, email_address: str) -> str:
        """Request authentication challenge token.
        
        Args:
            email_address: User email
            
        Returns:
            Challenge token
        """
        resp = self._request("authRequest", 100, {
            "application": APPLICATION,
            "applicationKey": APPLICATION_KEY,
            "build": "na",
            "deviceId": self.device_id,
            "deviceClass": "na",
            "platform": "na",
            "platformVersion": "na",
            "installationId": "na",
            "email": email_address
        })
        
        if not isinstance(resp, dict):
            raise Exception("Expected an object in the response")
        
        if "challengeToken" not in resp:
            raise Exception("Expected challengeToken in response")
        
        return resp["challengeToken"]
    
    def _authenticate(self, challenge_token: str, verify_token: str) -> None:
        """Authenticate with challenge and verify tokens.
        
        Args:
            challenge_token: Challenge token from auth request
            verify_token: Verify token generated from challenge
        """
        resp = self._request("authAuthenticate", 100, {
            "application": APPLICATION,
            "challengeToken": challenge_token,
            "verifyToken": verify_token
        })
        
        if not isinstance(resp, list):
            raise Exception(f"Expected an array got: {resp}")
        
        if len(resp) >= 1 and isinstance(resp[0], dict):
            self.renewal_token = resp[0].get("renewalToken")
        
        if len(resp) >= 2 and isinstance(resp[1], dict):
            self.user_id = resp[1].get("id")
