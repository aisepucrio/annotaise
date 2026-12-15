from rest_framework.exceptions import APIException

#nome intuitivo, trata as exceções e possíveis erros (caso a gente pense em mais possbilidades, novos podem ser adicionados)

class RoundAlreadyOpen(APIException):
    status_code = 409
    default_detail = "Já existe uma rodada aberta nesta sessão."
    default_code = "ROUND_ALREADY_OPEN"

class CrossSessionReference(APIException):
    status_code = 400
    default_detail = "Os objetos informados pertencem a sessões diferentes."
    default_code = "CROSS_SESSION_REFERENCE"