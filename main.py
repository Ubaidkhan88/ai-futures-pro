from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import httpx, os, math
from typing import Literal

app = FastAPI(title='AI Futures Pro API', version='0.1.0')
app.add_middleware(CORSMiddleware, allow_origins=os.getenv('CORS_ORIGINS','*').split(','), allow_credentials=False, allow_methods=['*'], allow_headers=['*'])
LIVE_BASE = 'https://fapi.binance.com'
TEST_BASE = 'https://demo-fapi.binance.com'

@app.get('/api/health')
def health(): return {'ok': True, 'app':'AI Futures Pro', 'trading':'disabled_until_secure_setup'}

@app.get('/api/market/{symbol}')
async def market(symbol: str, interval: str = '5m', limit: int = 200, environment: Literal['live','testnet']='live'):
    symbol=symbol.upper()
    if not symbol.endswith('USDT') or not symbol.isalnum(): raise HTTPException(400,'USDT perpetual symbols only')
    if interval not in {'5m','15m','1h','4h','1d'}: raise HTTPException(400,'Unsupported interval')
    limit=max(50,min(limit,500))
    base=LIVE_BASE if environment=='live' else TEST_BASE
    async with httpx.AsyncClient(timeout=12) as client:
        try:
            r=await client.get(base+'/fapi/v1/klines',params={'symbol':symbol,'interval':interval,'limit':limit})
            r.raise_for_status(); raw=r.json()
            t=await client.get(base+'/fapi/v1/ticker/price',params={'symbol':symbol}); t.raise_for_status()
        except Exception as e: raise HTTPException(502,f'Binance market data unavailable: {str(e)}')
    candles=[{'time':int(x[0]),'open':float(x[1]),'high':float(x[2]),'low':float(x[3]),'close':float(x[4]),'volume':float(x[5]),'closed':int(x[6]) < __import__('time').time()*1000} for x in raw]
    closes=[x['close'] for x in candles]
    def ema(vals, period):
        if len(vals)<period:return None
        k=2/(period+1); out=sum(vals[:period])/period
        for v in vals[period:]: out=v*k+out*(1-k)
        return out
    def rsi(vals, period=14):
        if len(vals)<period+1:return None
        dif=[vals[i]-vals[i-1] for i in range(1,len(vals))]
        gains=sum(max(x,0) for x in dif[-period:])/period
        losses=sum(max(-x,0) for x in dif[-period:])/period
        if losses==0:return 100.0
        return 100-100/(1+gains/losses)
    price=float(t.json()['price'])
    return {'symbol':symbol,'price':price,'interval':interval,'candles':candles,'indicators':{'ema20':ema(closes,20),'ema50':ema(closes,50),'rsi14':rsi(closes)},'source':'Binance USD-M Futures REST','environment':environment}

@app.get('/api/overview/{symbol}')
async def overview(symbol:str):
    # Multi-timeframe data for a conservative, rules-based watch signal; never submits orders.
    five=await market(symbol,'5m',120,'live'); fifteen=await market(symbol,'15m',120,'live')
    def bias(m):
        i=m['indicators']; p=m['price']
        if i['ema20'] is None or i['ema50'] is None:return 'UNKNOWN'
        return 'BULLISH' if p>i['ema20']>i['ema50'] else ('BEARISH' if p<i['ema20']<i['ema50'] else 'MIXED')
    b5,b15=bias(five),bias(fifteen)
    signal='NO TRADE'
    if b5==b15=='BULLISH': signal='LONG WATCH'
    if b5==b15=='BEARISH': signal='SHORT WATCH'
    return {'symbol':symbol.upper(),'price':five['price'],'bias5m':b5,'bias15m':b15,'signal':signal,'rsi5m':five['indicators']['rsi14'],'rsi15m':fifteen['indicators']['rsi14'],'note':'Rules-based educational signal only; wait for candle close and retest. No order is placed.'}

class OrderPreview(BaseModel):
    symbol:str=Field(pattern=r'^[A-Z0-9]{3,20}USDT$')
    side:Literal['BUY','SELL']
    quantity:float=Field(gt=0)
    leverage:int=Field(ge=1,le=5)
    mode:Literal['paper','testnet']='paper'

@app.post('/api/order/preview')
def order_preview(o:OrderPreview):
    return {'accepted':False,'mode':o.mode,'preview':o.model_dump(),'message':'Order execution is intentionally disabled in this starter build. Testnet execution requires secure server-side API-key setup, exchange filters, risk checks, and explicit confirmation.'}
