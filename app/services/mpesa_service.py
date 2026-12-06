"""Daraja adapter. Credentials stay server-side; never accept a browser payment result."""
import base64
import re
from datetime import datetime
from zoneinfo import ZoneInfo
import json
from urllib.request import Request,urlopen
from urllib.parse import urlencode
from flask import current_app


def phone_number(value):
    value=re.sub(r'[\s+-]','',value)
    if value.startswith('0'):value='254'+value[1:]
    if not re.fullmatch(r'254[17]\d{8}',value):raise ValueError('Enter a valid Kenyan M-Pesa phone number.')
    return value


class Mpesa:
    def __init__(self):
        self.config=current_app.config
        environment=self.config.get('MPESA_ENVIRONMENT','sandbox')
        if environment not in {'sandbox','production'}:raise ValueError('Invalid payment environment.')
        self.base='https://api.safaricom.co.ke' if environment=='production' else 'https://sandbox.safaricom.co.ke'
    def credentials(self):
        for key in ('MPESA_CONSUMER_KEY','MPESA_CONSUMER_SECRET','MPESA_PASSKEY','MPESA_PAYBILL','MPESA_CALLBACK_BASE','MPESA_CALLBACK_TOKEN'):
            if not self.config.get(key):raise ValueError('M-Pesa is not configured. Please use the Paybill instructions or contact support.')
        if not self.config['MPESA_CALLBACK_BASE'].startswith('https://') or len(self.config['MPESA_CALLBACK_TOKEN'])<32:raise ValueError('M-Pesa requires a public HTTPS callback and a strong callback token.')
        stamp=datetime.now(ZoneInfo('Africa/Nairobi')).strftime('%Y%m%d%H%M%S')
        password=base64.b64encode((self.config['MPESA_PAYBILL']+self.config['MPESA_PASSKEY']+stamp).encode()).decode()
        return dict(BusinessShortCode=self.config['MPESA_PAYBILL'],Password=password,Timestamp=stamp)
    def post(self,path,payload):
        auth=base64.b64encode((self.config['MPESA_CONSUMER_KEY']+':'+self.config['MPESA_CONSUMER_SECRET']).encode()).decode()
        token_request=Request(self.base+'/oauth/v1/generate?'+urlencode({'grant_type':'client_credentials'}),headers={'Authorization':'Basic '+auth})
        with urlopen(token_request,timeout=15) as response:token=json.load(response)['access_token']
        payment_request=Request(self.base+path,data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='POST')
        with urlopen(payment_request,timeout=25) as response:data=json.load(response)
        if data.get('errorCode'):raise ValueError('M-Pesa could not process this request. Please try again.')
        return data
    def push(self,invoice,phone):
        credentials=self.credentials()
        if invoice['paybill']!=self.config['MPESA_PAYBILL']:raise ValueError('This invoice uses a different Paybill. Contact support.')
        return self.post('/mpesa/stkpush/v1/processrequest',{**credentials,'TransactionType':'CustomerPayBillOnline','Amount':int(invoice['amount']),
            'PartyA':phone,'PartyB':invoice['paybill'],'PhoneNumber':phone,
            'CallBackURL':self.config['MPESA_CALLBACK_BASE'].rstrip('/')+'/payments/callback/'+self.config['MPESA_CALLBACK_TOKEN']+'/stk',
            'AccountReference':invoice['number'],'TransactionDesc':'Job posting '+str(invoice['months'])+' months'})
    def query(self,checkout):return self.post('/mpesa/stkpushquery/v1/query',{**self.credentials(),'CheckoutRequestID':checkout})
