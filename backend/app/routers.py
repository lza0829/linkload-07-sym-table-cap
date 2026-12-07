from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import service

api = APIRouter(prefix="/api")


class 目标体(BaseModel):
    件名: str = Field(default="boot.o")


class 归并体(BaseModel):
    件号: str | None = None


class 装袋体(BaseModel):
    袋名: str = Field(default="sym_full_ok")


class 废符体(BaseModel):
    符号: str | None = None


@api.get("/链况览")
def 链况览():
    return service.链况览()


@api.get("/列表/{name}")
def 列表(name: str):
    return service.列表(name)


@api.get("/链核位")
def 链核位():
    return service.链核位()


@api.post("/链面清匣")
def 链面清匣():
    return service.链面清匣()


@api.post("/纳入目标件")
def 纳入目标件(body: 目标体):
    return service.纳入目标件(body.件名)


@api.post("/归并符号")
def 归并符号(body: 归并体 | None = None):
    return service.归并符号(body.件号 if body is not None else None)


@api.post("/写重定位")
def 写重定位():
    return service.写重定位()


@api.post("/落盘映像")
def 落盘映像():
    return service.落盘映像()


@api.post("/钉段映轨")
def 钉段映轨():
    return service.钉段映轨()


@api.post("/抽装载谱")
def 抽装载谱():
    return service.抽装载谱()


@api.post("/打半截链票")
def 打半截链票():
    return service.打半截链票()


# ---------------------------------------------------------------- 07 满表闸

@api.get("/满表水位")
def 满表水位():
    return service.满表水位()


@api.get("/满表证")
def 满表证():
    return service.满表证档()


@api.post("/满表装袋")
def 满表装袋(body: 装袋体):
    return service.满表装袋(body.袋名)


@api.post("/满表灌满")
def 满表灌满():
    return service.满表灌满()


@api.post("/废符号")
def 废符号(body: 废符体 | None = None):
    return service.废符(body.符号 if body is not None else None)


@api.post("/满表证半写")
def 满表证半写():
    return service.满表证半写()


@api.post("/满表证残清")
def 满表证残清():
    return service.满表证残清()
