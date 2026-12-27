"""DataPOS Resto: shitje e pavarur, e njëjta databazë, firma, përdorues dhe stok."""
import uuid
from datetime import datetime, timezone
from typing import List, Literal
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from database import db
from auth import get_current_user
from sale_service import run_mongo_transaction

router = APIRouter(prefix="/resto", tags=["Resto"])


class Ingredient(BaseModel):
    product_id: str
    qty: float = Field(gt=0)  # në njësinë e produktit

class MenuItem(BaseModel):
    name: str = Field(min_length=1)
    category: str = "Të tjera"
    price: float = Field(ge=0)  # me TVSH
    recipe: List[Ingredient] = []

class Line(BaseModel):
    menu_id: str
    qty: int = Field(gt=0, le=999)

class Order(BaseModel):
    table: str
    items: List[Line]

class Pay(BaseModel):
    method: Literal["cash", "bank"]


def scope(user=Depends(get_current_user)):
    if not user.get("tenant_id"):
        raise HTTPException(403, "Kërkohet llogari e një firme")
    return user, {"tenant_id": user["tenant_id"]}

def now():
    return datetime.now(timezone.utc).isoformat()


@router.get("/menu")
async def menu(ctx=Depends(scope)):
    return await db.resto_menu.find(ctx[1], {"_id": 0}).to_list(1000)

@router.post("/menu")
async def add_menu(item: MenuItem, ctx=Depends(scope)):
    user, t = ctx
    if user["role"] not in ("admin", "manager"):
        raise HTTPException(403, "Vetëm admin/menaxher")
    cost = 0
    for ing in item.recipe:
        p = await db.products.find_one({"id": ing.product_id, **t})
        if not p:
            raise HTTPException(404, "Përbërësi nuk u gjet")
        cost += (p.get("purchase_price") or 0) * ing.qty
    doc = {**item.model_dump(), "id": str(uuid.uuid4()), "cost": round(cost, 4), **t}
    await db.resto_menu.insert_one(dict(doc))
    return doc

@router.get("/orders/open")
async def open_orders(ctx=Depends(scope)):
    return await db.resto_orders.find({**ctx[1], "status": "open"}, {"_id": 0}).to_list(500)

@router.post("/orders")
async def save_order(order: Order, ctx=Depends(scope)):
    user, t = ctx
    lines = []
    for line in order.items:
        m = await db.resto_menu.find_one({"id": line.menu_id, **t})
        if not m:
            raise HTTPException(404, "Artikulli nuk u gjet")
        lines.append({"menu_id": m["id"], "name": m["name"], "qty": line.qty,
                      "price": m["price"], "cost": m["cost"], "recipe": m["recipe"]})
    query = {**t, "table": order.table, "status": "open"}
    await db.resto_orders.update_one(query, {
        "$set": {"items": lines, "total": round(sum(l["qty"] * l["price"] for l in lines), 2)},
        "$setOnInsert": {"id": str(uuid.uuid4()), "created_at": now(), "user_id": user["id"]},
    }, upsert=True)
    return await db.resto_orders.find_one(query, {"_id": 0})

@router.post("/orders/{order_id}/pay")
async def pay(order_id: str, body: Pay, ctx=Depends(scope)):
    user, t = ctx

    async def work(session):
        query = {"id": order_id, "status": "open", **t}
        order = await db.resto_orders.find_one(query, {"_id": 0}, session=session)
        if not order or not order["items"]:
            raise HTTPException(409, "Porosia është paguar ose është bosh")
        stamp = now()
        await db.resto_orders.update_one(query, {"$set": {
            "status": "paid", "method": body.method, "paid_at": stamp, "paid_by": user["id"]}}, session=session)
        for line in order["items"]:
            for ing in line["recipe"]:
                used = ing["qty"] * line["qty"]
                await db.products.update_one({"id": ing["product_id"], **t},
                    {"$inc": {"current_stock": -used}, "$set": {"updated_at": stamp}}, session=session)
                await db.stock_movements.insert_one({"id": str(uuid.uuid4()), "product_id": ing["product_id"],
                    "quantity": used, "movement_type": "sale", "reason": "Restorant",
                    "sale_id": order_id, "user_id": user["id"], "created_at": stamp, **t}, session=session)
        return {"ok": True}

    return await run_mongo_transaction(db, work)

@router.get("/report")
async def report(ctx=Depends(scope)):
    start = datetime.now(ZoneInfo("Europe/Tirane")).replace(hour=0, minute=0, second=0, microsecond=0)
    query = {**ctx[1], "status": "paid", "paid_at": {"$gte": start.astimezone(timezone.utc).isoformat()}}
    orders = await db.resto_orders.find(query, {"_id": 0}).to_list(None)
    top, cost = {}, 0
    for o in orders:
        for l in o["items"]:
            top[l["name"]] = top.get(l["name"], 0) + l["qty"]
            cost += l["cost"] * l["qty"]
    total = sum(o["total"] for o in orders)
    return {"total": total, "count": len(orders), "profit": total - cost,
            "top": sorted(top.items(), key=lambda x: -x[1])[:5]}
