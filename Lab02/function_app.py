import azure.functions as func
import pandas as pd
import logging

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

@app.route(route="http_trigger")
def http_trigger(req: func.HttpRequest) -> func.HttpResponse:
    logging.info('Python HTTP trigger function processed a request.')

    id = req.params.get('id')
    if not id:
        try:
            req_body = req.get_json()
        except ValueError:
            pass
        else:
            id = req_body.get('id')
            
    solicitud = req.params.get('solicitud')
    if not solicitud:
        try:
            req_body = req.get_json()
        except ValueError:
            pass
        else:
            solicitud = req_body.get('solicitud')
    
    if id and solicitud:
        df = pd.read_excel("base_de_datos.xlsx")
        
        # si existe la persona la cargamos 
        if df['ID'].isin([int(id)]).any():
            df_persona = df[df['ID'] == int(id)]
        else:
            return func.HttpResponse(
                f"Warning: The: {id} it does't exist in the bank database", 
                status_code=404, 
                headers={"Content-Type":"text/html"}
                )
            
        # Get the personal data
        name = df_persona['NOMBRE'].values[0]
        salary = df_persona['SALARIO'].values[0]
        salary = "${:,.2f}".format(salary)
        max_loan =df_persona['PRESTAMO MAXIMO'].values[0]
        
        if(int(solicitud) <= max_loan):
            answer = "APPROVE"
        else: 
            answer = "DECLINE"
        
        max_loan = "${:,.2f}".format(max_loan)
        solicitud  = "${:,.2f}".format(int(solicitud)   )
        
        html_content = f""" 
            <html>
                <head><title>Azure Functions</title></head>
                <body>
                    <h2>Hi {name}</h2>
                    <p>With your     salary of {salary}, the bank can borrow you until {max_loan}</p>
                    <p>The request for a loan of {solicitud} was {answer}</p>
                </body>
            </html>
        """
        return func.HttpResponse(html_content, status_code=200, headers={"Content-Type":"text/html"})
    else:
        return func.HttpResponse(
             "ALERT: Please send the correct id for the customer and the correct loan requested.",
             status_code=200,
             headers={"Content-Type":"text/html"}
        )